"""``sz-testbed``: command line for the upstream test bed."""
from __future__ import annotations

import signal
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import anyio
import typer
from apscheduler import AsyncScheduler, JobOutcome

from .chime_plan import ChimeEvent, ChimeKind, build_chime_plan, next_whole_hour
from .chime_runner import ChimeReport, run_chime_plan
from .compressed_clock import CompressedClock
from .ding_dong import DingDongHandler
from .players import Player, SilentPlayer, default_player
from .sounds import SOUND_DIR, ogg_info, read_attribution
from .soundscape import (
    ChimeMoment,
    Soundscape,
    SoundscapeError,
    default_soundscape,
    find_soundscape,
    load_soundscape,
    packaged_soundscapes,
)

app = typer.Typer(no_args_is_help=True, help="Upstream test bed for ScheduleZero on APScheduler 4.x.")
soundscape_app = typer.Typer(no_args_is_help=True, help="Soundscapes: settings files that say which sounds the clock plays.")
app.add_typer(soundscape_app, name="soundscape")

Hours = Annotated[int, typer.Option(min=1, help="Hours of chimes to plan.")]
Start = Annotated[
    str | None,
    typer.Option(help="First whole hour, ISO 8601, read as UTC when it has no offset. Default: the next whole hour."),
]
Audio = Annotated[bool, typer.Option("--audio/--silent", help="Play the sounds or only log them.")]
Log = Annotated[Path | None, typer.Option(help="Also append each chime to this file.")]
Pause = Annotated[float, typer.Option(min=0.0, help="Seconds of silence after each sound.")]
Scape = Annotated[
    str | None,
    typer.Option(
        "--soundscape",
        help="A soundscape settings file, or the name of a packaged one. Default: the packaged default.",
    ),
]


def _player(audio: bool) -> Player:
    if not audio:
        return SilentPlayer()
    player = default_player()
    if not player.audible:
        typer.echo("No command-line audio player found; running silent.", err=True)
    return player


def _soundscape(reference: str | None) -> Soundscape:
    """The soundscape a command was asked for; a bad one is a usage error."""
    try:
        if reference is None:
            return default_soundscape()
        return load_soundscape(find_soundscape(reference))
    except SoundscapeError as error:
        raise typer.BadParameter(str(error), param_hint="--soundscape") from error


def _playing_seconds(events: list[ChimeEvent], pause: float, audible: bool, soundscape: Soundscape) -> float:
    """How long the plan's sounds take when played end to end.

    Each sound plays to its end before the next starts, so on a compressed
    clock an audible plan can still be ringing long after its last event was
    due.  A silent player completes at once and leaves only the pauses.
    """
    total = 0.0
    for event in events:
        chime = soundscape.chime(ChimeMoment.for_event(event), log_failure=False)
        total += (chime.duration_s if audible else 0.0) + pause * len(chime.names)
    return total


def _counted(names: tuple[str, ...]) -> str:
    """Sound names in playing order, a run of one name written once: ``a x3, b``."""
    runs: list[tuple[str, int]] = []
    for name in names:
        if runs and runs[-1][0] == name:
            runs[-1] = (name, runs[-1][1] + 1)
        else:
            runs.append((name, 1))
    return ", ".join(name if count == 1 else f"{name} x{count}" for name, count in runs) or "(silence)"


def _parse_start(start: str | None) -> datetime:
    if start is None:
        return next_whole_hour(datetime.now(UTC))
    parsed = datetime.fromisoformat(start)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@app.command()
def plan(hours: Hours = 48, start: Start = None) -> None:
    """Print the chime plan: hour bongs on the hour, quarter chimes between."""
    events = build_chime_plan(_parse_start(start), hours)
    for event in events:
        typer.echo(f"{event.at:%Y-%m-%d %H:%M} UTC  {event.job_id:28}  {event.method}({event.params})")
    bongs = sum(1 for event in events if event.kind is ChimeKind.HOUR_BONG)
    typer.echo(f"{len(events)} events: {bongs} hour bongs, {len(events) - bongs} quarter chimes")


@app.command()
def sounds() -> None:
    """List the sound files with their source, author and licence."""
    for row in read_attribution():
        path = SOUND_DIR / row.file
        typer.echo(f"{row.file}: {row.used_for}; {ogg_info(path).duration_s:.1f} s, {path.stat().st_size / 1024:.0f} KB")
        typer.echo(f"    {row.licence}, {row.author}, {row.source_url}")


@app.command()
def strike(
    hour: Annotated[int, typer.Argument(min=0, max=23, help="Hour on the 24-hour clock.")],
    audio: Audio = True,
    pause: Pause = 0.0,
    soundscape: Scape = None,
) -> None:
    """Strike one hour now, each strike after the one before has rung out."""
    handler = DingDongHandler(_player(audio), soundscape=_soundscape(soundscape), pause_after=pause)
    typer.echo(handler.play_hour_bongs({"hour": hour}))


@app.command()
def quarter(
    number: Annotated[int, typer.Argument(min=1, max=3, help="1 is :15, 2 is :30, 3 is :45.")],
    audio: Audio = True,
    pause: Pause = 0.0,
    soundscape: Scape = None,
) -> None:
    """Chime one quarter now."""
    handler = DingDongHandler(_player(audio), soundscape=_soundscape(soundscape), pause_after=pause)
    typer.echo(handler.play_quarter_chime({"quarter": number}))


@app.command()
def chime(
    hours: Hours = 48,
    window: Annotated[
        float | None,
        typer.Option(min=0.5, help="Compress the plan into this many real seconds. Omit to run in real time."),
    ] = None,
    start: Start = None,
    audio: Audio = False,
    log: Log = None,
    pause: Pause = 0.0,
    soundscape: Scape = None,
) -> None:
    """Run the chime plan on APScheduler and report how every event ran.

    With --window the plan plays on a compressed clock; without it the plan
    runs in real time, as a clock.  Silent, every sound completes at once.
    With --audio every sound plays to its end before the next starts, so a
    compressed plan keeps ringing after its window has passed.
    """
    sim_start = _parse_start(start)
    events = build_chime_plan(sim_start, hours)
    player = _player(audio)
    handler = DingDongHandler(player, soundscape=_soundscape(soundscape), log_path=log, pause_after=pause)
    grace = timedelta(seconds=90 + _playing_seconds(events, pause, player.audible, handler.soundscape))

    async def run() -> ChimeReport:
        async with AsyncScheduler() as scheduler:
            if window is None:
                clock = CompressedClock(sim_start=sim_start, real_start=sim_start, speedup=1.0)
            else:
                clock = CompressedClock.starting_soon(sim_start, hours * 3600 / window, lead=timedelta(seconds=1))
            return await run_chime_plan(scheduler, handler, events, clock, grace=grace)

    report = anyio.run(run)
    late_ms = sorted(run.lateness.total_seconds() * 1000 for run in report.runs)
    failed = [run for run in report.runs if run.outcome is not JobOutcome.success]
    typer.echo(f"planned {len(events)}, ran {len(report.runs)}, missing {len(report.missing)}, failed {len(failed)}")
    if late_ms:
        typer.echo(f"lateness ms: min {late_ms[0]:.1f}, median {late_ms[len(late_ms) // 2]:.1f}, max {late_ms[-1]:.1f}")
    if report.missing or failed:
        raise typer.Exit(code=1)


@app.command()
def serve(
    deploy: Annotated[
        bool,
        typer.Option(
            "--deploy/--test",
            envvar="DING_DONG_DEPLOY",
            help="DEPLOY: ding-dong-handler on 4245, server on 4243. TEST: ding-dong-test on 4246, server on 4242.",
        ),
    ] = False,
    handler_id: Annotated[str | None, typer.Option(envvar="SCHEDULEZERO_DING_DONG_ID")] = None,
    host: Annotated[str, typer.Option(envvar="SCHEDULEZERO_HANDLER_HOST")] = "127.0.0.1",
    port: Annotated[int | None, typer.Option(envvar="SCHEDULEZERO_HANDLER_PORT")] = None,
    server_host: Annotated[str, typer.Option(envvar="SCHEDULEZERO_SERVER_HOST")] = "127.0.0.1",
    server_port: Annotated[int | None, typer.Option(envvar="SCHEDULEZERO_SERVER_PORT")] = None,
    audio: Annotated[
        bool,
        typer.Option("--audio/--silent", envvar="SCHEDULEZERO_DING_DONG_AUDIO", help="Play the sounds or only log them."),
    ] = True,
    log: Log = None,
    pause: Pause = 0.0,
    soundscape: Scape = None,
) -> None:
    """Serve the handler over ZeroMQ to a ScheduleZero server that is already running.

    The test bed starts no server.  Needs the schedulezero dependency group.
    """
    try:
        from .ding_dong_zmq import DEPLOY_MODE, TEST_MODE, DingDongZMQHandler
    except ImportError as error:
        typer.echo(f"The scheduler package is not installed: {error}", err=True)
        raise typer.Exit(code=1) from error

    mode = DEPLOY_MODE if deploy else TEST_MODE
    chimes = DingDongHandler(
        _player(audio),
        soundscape=_soundscape(soundscape),
        log_path=log,
        mode="DEPLOY" if deploy else "TEST",
        pause_after=pause,
    )
    handler = DingDongZMQHandler(
        chimes,
        handler_id=handler_id or str(mode["handler_id"]),
        handler_address=f"tcp://{host}:{port or mode['handler_port']}",
        server_address=f"tcp://{server_host}:{server_port or mode['server_port']}",
    )
    signal.signal(signal.SIGINT, lambda _signum, _frame: handler.stop())
    signal.signal(signal.SIGTERM, lambda _signum, _frame: handler.stop())
    typer.echo(f"{handler.handler_id} serving on {handler.handler_address_hint}, server {handler.server_address}")
    handler.run()


@soundscape_app.command("plan")
def soundscape_plan(
    date: Annotated[
        str | None,
        typer.Option(help="First whole hour, as a date or an ISO 8601 time, read as UTC when it has no offset. Default: today."),
    ] = None,
    hours: Hours = 24,
    soundscape: Scape = None,
) -> None:
    """Dry run: print the sounds every chime would play, and play nothing.

    A rule sees only the date and time of its chime, so this is exactly what
    the clock would play.  A rule that fails is shown under its chime, which
    then lists its slots with no rule applied, and the command exits with 1.
    """
    scape = _soundscape(soundscape)
    try:
        start = _parse_start(date) if date else datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        events = build_chime_plan(start, hours)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--date") from error

    typer.echo(f"{scape.name}: {scape.path}")
    played: dict[str, int] = {}
    seconds = 0.0
    errors = 0
    for event in events:
        chime = scape.chime(ChimeMoment.for_event(event), log_failure=False)
        typer.echo(f"{event.at:%Y-%m-%d %a %H:%M}  {chime.moment.event:7}  {_counted(chime.names)}  ({chime.duration_s:.1f} s)")
        if chime.rule_error is not None:
            errors += 1
            typer.echo(f"    ! {chime.rule_error}; this chime plays its slots with no rule applied")
        for name in chime.names:
            played[name] = played.get(name, 0) + 1
        seconds += chime.duration_s
    typer.echo(f"{len(events)} chimes, {sum(played.values())} sounds, {seconds / 60:.1f} minutes of sound")
    typer.echo("sounds played: " + ", ".join(f"{name} x{count}" for name, count in played.items()))
    typer.echo(f"chimes with a rule error: {errors}")
    if errors:
        raise typer.Exit(code=1)


@soundscape_app.command("list")
def soundscape_list() -> None:
    """List the packaged soundscapes, by the name --soundscape takes."""
    for name, path in packaged_soundscapes().items():
        scape = load_soundscape(path)
        typer.echo(f"{name}: {scape.description}")
        typer.echo(f"    {path}")


@soundscape_app.command("check")
def soundscape_check(
    reference: Annotated[str, typer.Argument(help="A soundscape settings file, or the name of a packaged one.")],
) -> None:
    """Load a settings file, check all of it and print what it defines."""
    try:
        scape = load_soundscape(find_soundscape(reference))
    except SoundscapeError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"{scape.name}: {scape.path}")
    if scape.description:
        typer.echo(scape.description)
    typer.echo("sounds:")
    for sound in scape.sounds.values():
        typer.echo(f"    {sound.name}: {sound.path.name}, {sound.duration_s:.1f} s, {sound.licence}; {sound.use}")
    typer.echo("slots:")
    for slot, names in scape.slots.items():
        typer.echo(f"    {slot}: {', '.join(names) or '(silence)'}")
    typer.echo("rules: " + (", ".join(rule.name for rule in scape.rules) or "none"))
