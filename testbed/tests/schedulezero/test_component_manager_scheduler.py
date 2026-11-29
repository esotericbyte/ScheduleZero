"""ScheduleZero: the ComponentManager hands back a scheduler that is already running.

Tier: schedulezero.  Ported from ``tests/test_simple_schedule_execution.py`` and
``tests/test_20s_beep.py`` (hand-run scripts that need ``winsound`` and 30 s to
150 s) and from ``tests/test_component_manager.py::test_start_scheduler_only``,
which checks that a scheduler object exists but not that it runs anything.

What belongs to whom: APScheduler runs nothing until it is started
(``tests/upstream/test_scheduler_start.py``).  Calling ``start_in_background``
is ScheduleZero's job, done in ``ComponentManager.start_scheduler``.  A failure
here is ScheduleZero's.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import anyio
import pytest

pytest.importorskip("schedule_zero")

from apscheduler import AsyncScheduler, JobOutcome, JobReleased  # noqa: E402
from apscheduler.triggers.interval import IntervalTrigger  # noqa: E402
from schedule_zero.component_manager import ComponentManager  # noqa: E402

pytestmark = pytest.mark.anyio

SCHEDULER_ONLY = {
    "components": {
        "scheduler": {"enabled": True, "datastore": {"type": "memory"}},
        "event_broker": {"enabled": False},
        "web_server": {"enabled": False},
        "handlers": {"local": {"enabled": False}, "remote": {"enabled": False}},
        "zmq_client": {"enabled": False},
    }
}


def noop() -> None:
    return None


async def test_scheduler_only_config_starts_nothing_else() -> None:
    async with ComponentManager(SCHEDULER_ONLY) as manager:
        assert isinstance(manager.components["scheduler"], AsyncScheduler)
        assert manager.components["web_server"] is None
        assert manager.components["local_handlers"] is None
        assert manager.components["remote_handlers"] is None
        assert manager.components["zmq_client"] is None


async def test_schedule_added_to_the_managed_scheduler_runs_without_further_setup() -> None:
    released: list[JobReleased] = []
    async with ComponentManager(SCHEDULER_ONLY) as manager:
        scheduler = manager.components["scheduler"]
        scheduler.subscribe(released.append, JobReleased)
        start_time = datetime.now(UTC) + timedelta(seconds=0.3)
        await scheduler.add_schedule(noop, IntervalTrigger(seconds=0.2, start_time=start_time), id="beep")
        with anyio.fail_after(10):
            while len(released) < 3:
                await anyio.sleep(0.02)

    assert all(event.outcome is JobOutcome.success for event in released)
    assert [event.scheduled_start for event in released[:3]] == [
        start_time + timedelta(seconds=0.2) * n for n in range(3)
    ]
