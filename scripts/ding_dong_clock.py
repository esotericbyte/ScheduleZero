"""The ding-dong clock: ScheduleZero and the ding-dong server, running as real units.

Running the clock is the test of the path from the scheduler, over ZeroMQ,
to a remote handler. Nothing here asserts anything: each run leaves its
trace in the server's log, and the trace and the interface's Runs page say
how the clock has been doing.

    uv run scripts/ding_dong_clock.py run            # audible
    uv run scripts/ding_dong_clock.py run --silent   # logs the sounds only
    uv run scripts/ding_dong_clock.py trace          # the runs so far
    uv run scripts/ding_dong_clock.py trace --follow # and each one as it happens

``run`` starts the project's governor CLI, ``schedulezero start --deployment
clock``, and stays with it. The governor starts the ScheduleZero server
(HTTP on 8889, ZMQ on 4243) and the test bed's ding-dong server
(``sz-testbed serve --deploy``, on 4245), and keeps them as it always does.
Once the server is healthy and the handler has registered, ``run`` adds the
clock's four schedules through the HTTP API the interface uses: the hour
bongs on the hour and a quarter chime at 15, 30 and 45 minutes past, in UTC,
as the old clock struck. Adding them again replaces them, so a restart
leaves four. Ctrl+C, or SIGTERM to this script, reaches the governor, which
stops both units; ``run`` then exits with the governor's exit code.
``uv run schedulezero stop --deployment clock`` from another shell does the
same through the governor, and ``uv run schedulezero status --deployment
clock`` shows the units and the governor's PID.

The trace is the server's log, ``deployments/clock/logs/server.log``. Every
line the logger ``schedule_zero.run_trace`` writes is ``run_trace`` followed
by a JSON object: the event (``sent``, ``acknowledged``, ``retry``,
``finished``, ``failed``), the run's identity, the time, and when the run
was due.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Iterator

import httpx
import typer

from schedule_zero.deployment_config import get_deployment_config
from schedule_zero.job_execution_log import RUN_TRACE_MARKER

REPOSITORY = Path(__file__).resolve().parents[1]
DEPLOYMENT = "clock"
HANDLER_ID = "ding-dong-handler"

# The clock's schedules: (id, method, params, cron minute). In UTC.
CLOCK_SCHEDULES: tuple[tuple[str, str, dict[str, Any], int], ...] = (
    ("ding-dong-hour", "play_hour_bongs", {}, 0),
    ("ding-dong-quarter-1", "play_quarter_chime", {"quarter": 1}, 15),
    ("ding-dong-quarter-2", "play_quarter_chime", {"quarter": 2}, 30),
    ("ding-dong-quarter-3", "play_quarter_chime", {"quarter": 3}, 45),
)
# A chime more than this many seconds late, after the server was down or
# busy at its time, is skipped rather than struck late.
MISFIRE_GRACE_S = 60.0

app = typer.Typer(no_args_is_help=True, help="Run the ding-dong clock on ScheduleZero, and read its run trace.")


def _say(text: str) -> None:
    typer.echo(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z  {text}")


def _server_log() -> Path:
    return REPOSITORY / "deployments" / DEPLOYMENT / "logs" / "server.log"


def _wait_until_ready(client: httpx.Client, timeout: float, governor: subprocess.Popen) -> str | None:
    """Wait for a healthy server and a registered handler. Returns what is still missing, or None."""
    deadline = time.monotonic() + timeout
    missing = "the server did not answer"
    while time.monotonic() < deadline:
        if governor.poll() is not None:
            return f"the governor exited with {governor.returncode}"
        try:
            health = client.get("/api/health")
            if health.status_code != 200:
                missing = f"the server is not healthy: {health.json().get('status')}"
            else:
                handlers = client.get("/api/handlers").json()["handlers"]
                handler = next((h for h in handlers if h["id"] == HANDLER_ID), None)
                if handler is None:
                    missing = f"{HANDLER_ID} has not registered"
                elif handler["status"] != "Connected":
                    missing = f"{HANDLER_ID} is {handler['status']}"
                else:
                    return None
        except httpx.HTTPError as error:
            missing = f"the server did not answer: {error}"
        time.sleep(1.0)
    return missing


def _add_clock_schedules(client: httpx.Client) -> None:
    for schedule_id, method, params, minute in CLOCK_SCHEDULES:
        response = client.post(
            "/api/schedule",
            json={
                "handler_id": HANDLER_ID,
                "job_method": method,
                "job_params": params,
                "job_id": schedule_id,
                "trigger": {"type": "cron", "minute": minute, "second": 0, "timezone": "UTC"},
                "misfire_grace_time": MISFIRE_GRACE_S,
                "conflict_policy": "replace",
            },
        )
        response.raise_for_status()
        _say(f"schedule {schedule_id}: {method}({params}) at minute {minute:02d} of every hour, UTC")


@app.command()
def run(
    audio: Annotated[bool, typer.Option("--audio/--silent", help="Play the chimes, or only log them.")] = True,
    ready_timeout: Annotated[float, typer.Option(min=1.0, help="Seconds to wait for the server and handler to come up.")] = 90.0,
) -> None:
    """Start the clock deployment under the governor, add the clock's schedules, and stay until it stops."""
    deployment = get_deployment_config(DEPLOYMENT)
    environment = {
        **os.environ,
        # The ding-dong server reads this; the governor's command names no mode.
        "SCHEDULEZERO_DING_DONG_AUDIO": "true" if audio else "false",
        # The server reads its handler registry from this variable only;
        # without it the clock shares the default deployment's registry file.
        "SCHEDULEZERO_REGISTRY_PATH": os.environ.get("SCHEDULEZERO_REGISTRY_PATH", deployment.registry_file),
    }
    _say(f"starting the {DEPLOYMENT} deployment under the governor, {'audible' if audio else 'silent'}")
    governor = subprocess.Popen(
        ["uv", "run", "schedulezero", "start", "--deployment", DEPLOYMENT],
        cwd=REPOSITORY,
        env=environment,
    )
    # Ctrl+C reaches the governor from the terminal; SIGTERM is passed on.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, lambda _signum, _frame: governor.send_signal(signal.SIGTERM))

    base_url = f"http://{deployment.http_host}:{deployment.http_port}"
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        missing = _wait_until_ready(client, ready_timeout, governor)
        if missing is not None:
            _say(f"not ready after {ready_timeout:g} s: {missing}; stopping the governor")
            governor.send_signal(signal.SIGTERM)
            governor.wait()
            raise typer.Exit(code=1)
        _say(f"server healthy and {HANDLER_ID} registered")
        _add_clock_schedules(client)

    _say(f"interface: {base_url}/runs   trace: uv run scripts/ding_dong_clock.py trace --follow")
    _say("running; Ctrl+C stops both units")
    code = governor.wait()
    _say(f"the governor exited with {code}")
    raise typer.Exit(code=code)


# --- The trace -------------------------------------------------------------


@dataclass
class Run:
    run_id: str
    job_id: str
    handler_id: str
    method_name: str
    due_at: str | None = None
    events: dict[str, str] = field(default_factory=dict)
    status: str | None = None
    error: str | None = None
    handler_started_at: str | None = None
    handler_ended_at: str | None = None


def _trace_events(lines: Iterator[str]) -> Iterator[dict[str, Any]]:
    marker = f" {RUN_TRACE_MARKER} "
    for line in lines:
        at = line.find(marker)
        if at < 0:
            continue
        try:
            yield json.loads(line[at + len(marker):])
        except json.JSONDecodeError:
            continue


def _apply(runs: dict[str, Run], event: dict[str, Any]) -> Run:
    run = runs.get(event["run_id"])
    if run is None:
        run = runs[event["run_id"]] = Run(
            event["run_id"], event["job_id"], event["handler_id"], event["method_name"]
        )
    run.due_at = event.get("due_at") or run.due_at
    name = event["event"]
    # A second sent is a delivery attempt after a failed one; keep the first.
    if name == "sent":
        run.events.setdefault(name, event["at"])
    else:
        run.events[name] = event["at"]
    if name in ("finished", "failed"):
        run.status = event.get("status")
        run.error = event.get("error")
        run.handler_started_at = event.get("handler_started_at")
        run.handler_ended_at = event.get("handler_ended_at")
    return run


def _clock(value: str | None) -> str:
    return datetime.fromisoformat(value).strftime("%H:%M:%S.%f")[:-3] if value else "-"


def _seconds(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def _row(run: Run) -> str:
    ended = run.events.get("finished") or run.events.get("failed")
    day = datetime.fromisoformat(run.due_at or run.events.get("sent") or ended).strftime("%Y-%m-%d")
    outcome = run.status or "open"
    line = (
        f"{day} due {_clock(run.due_at)} sent {_clock(run.events.get('sent'))} "
        f"ack {_clock(run.events.get('acknowledged'))} end {_clock(ended)}  "
        f"{outcome:9} {run.job_id:20} {run.method_name}  run {run.run_id}"
    )
    if run.error:
        line += f"\n    error: {run.error}"
    return line


def _summary(runs: list[Run]) -> str:
    finished = sum(1 for run in runs if run.status == "success")
    failed = sum(1 for run in runs if run.status not in (None, "success"))
    open_runs = sum(1 for run in runs if run.status is None)
    late = [s for run in runs if (s := _seconds(run.due_at, run.events.get("sent"))) is not None]
    ack = [s for run in runs if (s := _seconds(run.events.get("sent"), run.events.get("acknowledged"))) is not None]
    text = f"{len(runs)} runs: {finished} finished, {failed} failed, {open_runs} not ended"
    if late:
        text += f"; sent after due: max {max(late) * 1000:.0f} ms"
    if ack:
        text += f"; acknowledged after sent: max {max(ack) * 1000:.0f} ms"
    return text


@app.command()
def trace(
    log: Annotated[Path | None, typer.Option(help="The server log to read. Default: the clock deployment's.")] = None,
    last: Annotated[int | None, typer.Option(min=1, help="Show only the newest this many runs.")] = None,
    follow: Annotated[bool, typer.Option(help="After the runs so far, print each trace event as it is written.")] = False,
) -> None:
    """The runs in the trace, oldest first: due, sent, acknowledged, ended, and how each ended."""
    path = log or _server_log()
    if not path.exists():
        typer.echo(f"No trace yet: {path} does not exist.", err=True)
        raise typer.Exit(code=1)

    runs: dict[str, Run] = {}
    with path.open(encoding="utf-8", errors="replace") as handle:
        for event in _trace_events(handle):
            _apply(runs, event)
        shown = list(runs.values())[-last:] if last else list(runs.values())
        for run in shown:
            typer.echo(_row(run))
        typer.echo(_summary(list(runs.values())))
        if not follow:
            return
        while True:
            line = handle.readline()
            if not line:
                time.sleep(0.5)
                continue
            for event in _trace_events(iter([line])):
                run = _apply(runs, event)
                typer.echo(f"{_clock(event['at'])} {event['event']:12} {run.job_id:20} {run.method_name}  run {run.run_id}"
                           + (f"  {event['error']}" if event.get("error") else ""))


if __name__ == "__main__":
    app()
