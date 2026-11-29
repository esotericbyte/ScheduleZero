"""ScheduleZero: an AutonomousHandler runs the schedules its setup() adds.

Tier: schedulezero.  Ported from ``tests/test_autonomous_handler.py`` and the
initialisation test of ``tests/test_ding_dong_pytest.py``.

The old test passes whether or not the schedule ever runs: it prints "known
APScheduler 4.x issue" and carries on.  On APScheduler 4.0.0a6 the schedule
does run, so this port requires it.  The old tests also write an SQLite job
store under ``deployments/``; this one passes a memory store in its config.

A failure here is ScheduleZero's first: the handler builds its scheduler
through the ComponentManager and names its schedules itself.
"""
from __future__ import annotations

import asyncio
import contextlib

import anyio
import pytest

pytest.importorskip("schedule_zero")

from schedule_zero.autonomous_handler import AutonomousHandler  # noqa: E402

pytestmark = pytest.mark.anyio

MEMORY_CONFIG = {
    "deployment": {"name": "testbed", "mode": "autonomous"},
    "components": {
        "web_server": {"enabled": False},
        "scheduler": {"enabled": True, "datastore": {"type": "memory"}},
        "event_broker": {"enabled": False},
        "handlers": {"local": {"enabled": True, "modules": []}, "remote": {"enabled": False}},
        "zmq_client": {"enabled": False},
    },
}

counts = {"ding": 0, "dong": 0}


def ding() -> str:
    counts["ding"] += 1
    return f"ding_{counts['ding']}"


def dong() -> str:
    counts["dong"] += 1
    return f"dong_{counts['dong']}"


class DingDongAutonomousHandler(AutonomousHandler):
    """The old test's handler, with its 15 s and 60 s intervals run 100 times faster."""

    def __init__(self) -> None:
        super().__init__(handler_id="ding-dong-test", deployment="testbed", config=MEMORY_CONFIG)

    async def setup(self) -> None:
        self.register_handler(ding)
        self.register_handler(dong)
        await self.add_schedule(ding, "interval", seconds=0.15)
        await self.add_schedule(dong, "interval", seconds=0.6)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"  # AutonomousHandler.run() uses asyncio directly


async def test_setup_schedules_run_and_are_named_after_the_handler() -> None:
    counts.update(ding=0, dong=0)
    handler = DingDongAutonomousHandler()
    run_task = asyncio.create_task(handler.run())
    try:
        with anyio.fail_after(10):
            while counts["ding"] < 4 or counts["dong"] < 2:
                await anyio.sleep(0.02)

        schedules = await handler.scheduler.get_schedules()
        assert sorted(schedule.id for schedule in schedules) == ["ding-dong-test_ding", "ding-dong-test_dong"]
        assert counts["ding"] > counts["dong"], "the 0.15 s schedule ran no more often than the 0.6 s one"

        assert handler.local_registry is not None
        assert handler.is_online() is False
    finally:
        run_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await run_task
