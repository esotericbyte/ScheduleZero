"""APScheduler: which callables can be scheduled directly.

Tier: upstream.  This file imports only APScheduler, anyio and pytest, so it
can be lifted out and run on its own as a reproduction.

Origin: ``tests/test_ding_dong_pytest.py`` and ``tests/test_autonomous_handler.py``
keep their tasks at module level with the note "APScheduler 4.x requires
serializable functions".  That is narrower than the note says: a lambda and a
nested function are refused, a bound method is accepted, and any callable at
all can be scheduled once ``configure_task`` has given it a task id.

Observed on APScheduler 4.0.0a6.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import anyio
import pytest
from apscheduler import AsyncScheduler, JobOutcome, JobReleased, SerializationError
from apscheduler.triggers.date import DateTrigger

pytestmark = pytest.mark.anyio


class Bell:
    def __init__(self, name: str) -> None:
        self.name = name
        self.rung: list[tuple[str, object]] = []

    def ring(self, params: object = None) -> None:
        self.rung.append((self.name, params))


def soon() -> DateTrigger:
    return DateTrigger(datetime.now(UTC) + timedelta(seconds=0.2))


async def wait_for_releases(released: list[JobReleased], count: int) -> None:
    with anyio.fail_after(5):
        while len(released) < count:
            await anyio.sleep(0.01)


async def test_lambda_is_refused() -> None:
    async with AsyncScheduler() as scheduler:
        with pytest.raises(SerializationError):
            await scheduler.add_schedule(lambda: None, soon(), id="lambda")


async def test_nested_function_is_refused() -> None:
    def nested() -> None:
        return None

    async with AsyncScheduler() as scheduler:
        with pytest.raises(SerializationError):
            await scheduler.add_schedule(nested, soon(), id="nested")


async def test_bound_methods_are_accepted_and_run_on_their_own_instance() -> None:
    first, second = Bell("first"), Bell("second")
    released: list[JobReleased] = []
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        await scheduler.add_schedule(first.ring, soon(), id="first", args=[{"hour": 1}])
        await scheduler.add_schedule(second.ring, soon(), id="second", args=[{"hour": 2}])
        await scheduler.start_in_background()
        await wait_for_releases(released, 2)

    assert all(event.outcome is JobOutcome.success for event in released)
    assert first.rung == [("first", {"hour": 1})]
    assert second.rung == [("second", {"hour": 2})]
    # Both schedules share one task, named after the class, not the instance.
    assert {event.task_id for event in released} == {f"{__name__}:Bell.ring"}


async def test_configured_task_id_schedules_any_callable() -> None:
    bell = Bell("configured")
    released: list[JobReleased] = []
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        await scheduler.configure_task("bell.ring", func=bell.ring)
        await scheduler.configure_task("bell.lambda", func=lambda params: bell.ring(params))
        await scheduler.add_schedule("bell.ring", soon(), id="by_method", args=[{"quarter": 1}])
        await scheduler.add_schedule("bell.lambda", soon(), id="by_lambda", args=[{"quarter": 2}])
        await scheduler.start_in_background()
        await wait_for_releases(released, 2)

    assert all(event.outcome is JobOutcome.success for event in released)
    assert sorted(bell.rung, key=str) == [("configured", {"quarter": 1}), ("configured", {"quarter": 2})]
    assert {event.task_id for event in released} == {"bell.ring", "bell.lambda"}
