"""APScheduler: entering the scheduler does not start it.

Tier: upstream.  This file imports only APScheduler, anyio and pytest, so it
can be lifted out and run on its own as a reproduction.

Origin: ``tests/test_autonomous_handler.py`` tolerates a schedule that never
runs and calls it "a known APScheduler 4.x issue".  It is not a defect.
``async with AsyncScheduler()`` only initialises the scheduler; schedules are
processed once ``start_in_background()`` or ``run_until_stopped()`` is called.

Observed on APScheduler 4.0.0a6.
"""
from __future__ import annotations

import anyio
import pytest
from apscheduler import AsyncScheduler
from apscheduler.triggers.interval import IntervalTrigger

pytestmark = pytest.mark.anyio

ticks: list[int] = []


def tick() -> None:
    ticks.append(len(ticks))


async def test_schedule_runs_only_after_the_scheduler_is_started() -> None:
    ticks.clear()
    async with AsyncScheduler() as scheduler:
        await scheduler.add_schedule(tick, IntervalTrigger(seconds=0.1), id="tick")

        await anyio.sleep(0.5)
        assert ticks == [], "an initialised but unstarted scheduler ran a schedule"

        await scheduler.start_in_background()
        with anyio.fail_after(5):
            while len(ticks) < 2:
                await anyio.sleep(0.02)
