"""APScheduler: where a synchronous job runs under AsyncScheduler.

Tier: upstream.  This file imports only APScheduler, anyio and pytest, so it
can be lifted out and run on its own as a reproduction.

Origin: the chime handlers in ``tests/`` are synchronous and block while they
play (24 bongs take most of a minute), and ``AutonomousHandler.add_schedule``
passes such functions straight to ``AsyncScheduler.add_schedule``.

What this pins down: on APScheduler 4.0.0a6 an ``AsyncScheduler`` gives every
task the ``async`` job executor by default, whether or not the function is a
coroutine function.  A synchronous function then runs on the event loop
thread, and while it blocks, no other job starts.  Naming the ``threadpool``
executor moves it to a worker thread.  If a later release picks the executor
from the kind of function, the first two tests here fail, and that is the
signal to revisit every place that names ``threadpool`` by hand.
"""
from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta

import anyio
import pytest
from apscheduler import AsyncScheduler, JobOutcome, JobReleased
from apscheduler.triggers.date import DateTrigger

pytestmark = pytest.mark.anyio

BLOCK_SECONDS = 0.6
threads: dict[str, str] = {}


def blocking_job() -> None:
    threads["blocking"] = threading.current_thread().name
    time.sleep(BLOCK_SECONDS)


def quick_job() -> None:
    threads["quick"] = threading.current_thread().name


async def run_blocking_then_quick(blocking_executor: str | None) -> dict[str, JobReleased]:
    """Start a blocking job, with a quick job due 0.2 s into the block."""
    threads.clear()
    released: list[JobReleased] = []
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        base = datetime.now(UTC) + timedelta(seconds=0.3)
        executor = {} if blocking_executor is None else {"job_executor": blocking_executor}
        await scheduler.add_schedule(blocking_job, DateTrigger(base), id="blocking", **executor)
        await scheduler.add_schedule(quick_job, DateTrigger(base + timedelta(seconds=0.2)), id="quick")
        await scheduler.start_in_background()
        with anyio.fail_after(10):
            while len(released) < 2:
                await anyio.sleep(0.01)
    assert all(event.outcome is JobOutcome.success for event in released)
    return {str(event.schedule_id): event for event in released}


async def test_sync_function_gets_the_async_executor_by_default() -> None:
    async with AsyncScheduler() as scheduler:
        task = await scheduler.configure_task("quick", func=quick_job)
        assert task.job_executor == "async"


async def test_blocking_sync_job_holds_up_other_jobs_by_default() -> None:
    released = await run_blocking_then_quick(blocking_executor=None)

    assert threads["blocking"] == threading.current_thread().name, "the sync job left the event loop thread"
    lateness = released["quick"].started_at - released["quick"].scheduled_start
    # Due 0.2 s into a 0.6 s block, the quick job starts about 0.4 s late.
    assert lateness > timedelta(seconds=0.25)


async def test_threadpool_executor_keeps_a_blocking_job_off_the_event_loop() -> None:
    released = await run_blocking_then_quick(blocking_executor="threadpool")

    assert threads["blocking"] != threading.current_thread().name
    lateness = released["quick"].started_at - released["quick"].scheduled_start
    assert lateness < timedelta(seconds=0.2)
