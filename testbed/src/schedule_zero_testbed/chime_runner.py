"""Schedule a chime plan on APScheduler and report how each event ran.

Everything here goes through APScheduler's public API:

1. ``configure_task`` gives each handler method an explicit task id and puts it
   on the ``threadpool`` job executor.  On APScheduler 4.0.0a6 an
   ``AsyncScheduler`` runs a synchronous task function on the event loop thread
   unless told otherwise, and striking 24 bongs one after another blocks for
   204 s (``tests/upstream/test_job_executors.py`` pins that behaviour down).
   On a worker thread the strike holds up no other job.
2. ``add_schedule`` with a ``DateTrigger`` schedules each event once, at the
   real instant the compressed clock gives it.  The event's own time, the
   simulated one, goes with it as ``params["at"]``, so a soundscape's rules
   see the date and time the chime is for.
3. ``subscribe`` to ``JobReleased`` collects, per event, the scheduled start,
   the actual start and the outcome as APScheduler itself reports them.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import anyio
from apscheduler import AsyncScheduler, JobOutcome, JobReleased
from apscheduler.triggers.date import DateTrigger

from .chime_plan import ChimeEvent
from .compressed_clock import CompressedClock
from .ding_dong import DingDongHandler

TASK_PREFIX = "ding_dong"
JOB_EXECUTOR = "threadpool"


@dataclass(frozen=True)
class ChimeRun:
    """How APScheduler ran one planned event."""

    event: ChimeEvent
    scheduled_start: datetime
    started_at: datetime
    outcome: JobOutcome
    exception_message: str | None

    @property
    def lateness(self) -> timedelta:
        return self.started_at - self.scheduled_start


@dataclass
class ChimeReport:
    """The result of running a chime plan."""

    plan: Sequence[ChimeEvent]
    runs: list[ChimeRun] = field(default_factory=list)
    unexpected_schedule_ids: list[str] = field(default_factory=list)

    @property
    def missing(self) -> list[ChimeEvent]:
        ran = {run.event.job_id for run in self.runs}
        return [event for event in self.plan if event.job_id not in ran]

    @property
    def max_lateness(self) -> timedelta:
        return max((run.lateness for run in self.runs), default=timedelta(0))


def task_id(method: str) -> str:
    return f"{TASK_PREFIX}.{method}"


async def schedule_chime_plan(
    scheduler: AsyncScheduler,
    handler: DingDongHandler,
    plan: Sequence[ChimeEvent],
    clock: CompressedClock,
) -> None:
    """Add one ``DateTrigger`` schedule per planned event."""
    for method in sorted({event.method for event in plan}):
        await scheduler.configure_task(
            task_id(method), func=getattr(handler, method), job_executor=JOB_EXECUTOR
        )
    for event in plan:
        await scheduler.add_schedule(
            task_id(event.method),
            DateTrigger(clock.to_real(event.at)),
            id=event.job_id,
            args=[{**event.params, "at": event.at.isoformat()}],
        )


async def run_chime_plan(
    scheduler: AsyncScheduler,
    handler: DingDongHandler,
    plan: Sequence[ChimeEvent],
    clock: CompressedClock,
    *,
    grace: timedelta = timedelta(seconds=5),
) -> ChimeReport:
    """Schedule ``plan``, let it play out on ``clock`` and report every run.

    ``scheduler`` must be initialised (entered as a context manager); this
    function starts its background processing.  Returns as soon as every event
    has been released, or once ``grace`` has passed after the last one was due.
    """
    by_job_id = {event.job_id: event for event in plan}
    report = ChimeReport(plan=plan)
    all_released = anyio.Event()

    def on_job_released(event: JobReleased) -> None:
        planned = by_job_id.get(event.schedule_id or "")
        if planned is None:
            report.unexpected_schedule_ids.append(str(event.schedule_id))
            return
        report.runs.append(
            ChimeRun(
                event=planned,
                scheduled_start=event.scheduled_start,
                started_at=event.started_at,
                outcome=event.outcome,
                exception_message=event.exception_message,
            )
        )
        if len(report.runs) >= len(plan):
            all_released.set()

    subscription = scheduler.subscribe(on_job_released, JobReleased)
    try:
        await schedule_chime_plan(scheduler, handler, plan, clock)
        await scheduler.start_in_background()
        last_due = max((clock.to_real(event.at) for event in plan), default=clock.real_start)
        timeout = (last_due + grace - datetime.now(UTC)).total_seconds()
        with anyio.move_on_after(max(timeout, 0)):
            await all_released.wait()
    finally:
        subscription.unsubscribe()
    return report
