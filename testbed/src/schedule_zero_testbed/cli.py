"""``sz-testbed``: command line for the upstream test bed."""
from __future__ import annotations

import signal
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import anyio
import typer
from apscheduler import AsyncScheduler, JobOutcome

from .chime_plan import ChimeKind, build_chime_plan, next_whole_hour
from .chime_runner import ChimeReport, run_chime_plan
from .compressed_clock import CompressedClock
from .ding_dong import DingDongHandler
from .players import Player, SilentPlayer, default_player
from .sounds import SOUND_DIR, ogg_info, read_attribution

app = typer.Typer(no_args_is_help=True, help="Upstream test bed for ScheduleZero on APScheduler 4.x.")

Hours = Annotated[int, typer.Option(min=1, help="Hours of chimes to plan.")]
Start = Annotated[
    str | None,
    typer.Option(help="First whole hour, ISO 8601, read as UTC when it has no offset. Default: the next whole hour."),
]
Audio = Annotated[bool, typer.Option("--audio/--silent", help="Play the sounds or only log them.")]
Log = Annotated[Path | None, typer.Option(help="Also append each chime to this file.")]


def _player(audio: bool) -> Player:
    if not audio:
        return SilentPlayer()
    player = default_player()
    if not player.audible:
        typer.echo("No command-line audio player found; running silent.", err=True)
    return player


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
) -> None:
    """Strike one hour now."""
    typer.echo(DingDongHandler(_player(audio)).play_hour_bongs({"hour": hour}))


@app.command()
def quarter(
    number: Annotated[int, typer.Argument(min=1, max=3, help="1 is :15, 2 is :30, 3 is :45.")],
    audio: Audio = True,
) -> None:
    """Chime one quarter now."""
    typer.echo(DingDongHandler(_player(audio)).play_quarter_chime({"quarter": number}))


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
) -> None:
    """Run the chime plan on APScheduler and report how every event ran.

    With --window the plan plays on a compressed clock and the handler does not
    pause between strikes; without it the plan runs in real time, as a clock.
    """
    sim_start = _parse_start(start)
    events = build_chime_plan(sim_start, hours)
    player = _player(audio)
    if window is None:
        handler = DingDongHandler(player, log_path=log)
    else:
        handler = DingDongHandler(player, log_path=log, sleep=lambda _seconds: None)

    async def run() -> ChimeReport:
        async with AsyncScheduler() as scheduler:
            if window is None:
                clock = CompressedClock(sim_start=sim_start, real_start=sim_start, speedup=1.0)
            else:
                clock = CompressedClock.starting_soon(sim_start, hours * 3600 / window, lead=timedelta(seconds=1))
            return await run_chime_plan(scheduler, handler, events, clock, grace=timedelta(seconds=90))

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
    audio: Audio = True,
    log: Log = None,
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
    chimes = DingDongHandler(_player(audio), log_path=log, mode="DEPLOY" if deploy else "TEST")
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
