"""APScheduler: when an IntervalTrigger first fires, and that it does not drift.

Tier: upstream.  This file imports only APScheduler, anyio and pytest, so it
can be lifted out and run on its own as a reproduction.

Origin: ``tests/test_20s_beep.py``, ``tests/test_simple_schedule_execution.py``
and ``tests/test_scheduler_with_sounds.py``, three hand-run scripts that beep
on 20 s, 40 s and 120 s intervals for 150 s and set ``start_time`` "to prevent
immediate execution".  The same timeline runs here 50 times faster (0.4 s,
0.8 s and 2.4 s over 3 s) and is checked against the fire times APScheduler
reports, instead of by ear.

Observed on APScheduler 4.0.0a6.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import anyio
import pytest
from apscheduler import AsyncScheduler, JobOutcome, JobReleased
from apscheduler.triggers.interval import IntervalTrigger

pytestmark = pytest.mark.anyio


def noop() -> None:
    return None


async def wait_for_releases(released: list[JobReleased], count: int, timeout: float) -> None:
    with anyio.fail_after(timeout):
        while len(released) < count:
            await anyio.sleep(0.01)


async def test_interval_without_start_time_fires_at_once() -> None:
    released: list[JobReleased] = []
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        trigger = IntervalTrigger(seconds=30)
        await scheduler.add_schedule(noop, trigger, id="every_30s")
        await scheduler.start_in_background()
        await wait_for_releases(released, 1, timeout=5)
        await anyio.sleep(0.3)

    assert len(released) == 1
    # The first fire time is the moment the trigger was built, not one interval later.
    assert released[0].scheduled_start == trigger.start_time
    assert datetime.now(UTC) - trigger.start_time < timedelta(seconds=10)


async def test_interval_with_future_start_time_waits_for_it() -> None:
    released: list[JobReleased] = []
    start_time = datetime.now(UTC) + timedelta(seconds=0.8)
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        await scheduler.add_schedule(noop, IntervalTrigger(seconds=30, start_time=start_time), id="later")
        await scheduler.start_in_background()

        await anyio.sleep(0.4)
        assert released == [], "the schedule ran before its start_time"
        await wait_for_releases(released, 1, timeout=5)

    assert released[0].scheduled_start == start_time
    assert released[0].started_at >= start_time


async def test_three_intervals_fire_on_a_fixed_grid() -> None:
    """Fire times are start_time + n * interval: they do not drift with run times."""
    intervals = {"fast": 0.4, "medium": 0.8, "slow": 2.4}
    expected_runs = {"fast": 7, "medium": 3, "slow": 1}
    window = timedelta(seconds=3.0)

    released: list[JobReleased] = []
    base = datetime.now(UTC) + timedelta(seconds=0.3)
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        for name, seconds in intervals.items():
            trigger = IntervalTrigger(seconds=seconds, start_time=base + timedelta(seconds=seconds))
            await scheduler.add_schedule(noop, trigger, id=name)
        await scheduler.start_in_background()
        await anyio.sleep((base + window - datetime.now(UTC)).total_seconds() + 0.1)

    in_window = [event for event in released if event.scheduled_start <= base + window]
    for name, seconds in intervals.items():
        fire_times = [event.scheduled_start for event in in_window if event.schedule_id == name]
        grid = [base + timedelta(seconds=seconds) * n for n in range(1, expected_runs[name] + 1)]
        assert fire_times == grid, f"{name}: fire times left the start_time + n * interval grid"
    assert all(event.outcome is JobOutcome.success for event in in_window)
    assert max(event.started_at - event.scheduled_start for event in in_window) < timedelta(seconds=0.2)
