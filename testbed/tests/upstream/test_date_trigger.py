"""APScheduler: what a DateTrigger accepts, and how one-shot schedules run and end.

Tier: upstream.  This file imports only APScheduler, anyio and pytest, so it
can be lifted out and run on its own as a reproduction.

Origin: ``tests/test_date_trigger_formats.py`` posts ISO strings and Unix
timestamps to a running ScheduleZero server, and ``tests/schedule_ding_dongs.py``
schedules 192 one-shot events through it.  The parts of that which are
APScheduler's own behaviour are checked here without any server; ScheduleZero's
conversion of timestamps is checked in ``tests/schedulezero``.

Observed on APScheduler 4.0.0a6.
"""
from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta, timezone

import anyio
import pytest
from apscheduler import AsyncScheduler, JobOutcome, JobReleased, ScheduleRemoved
from apscheduler.triggers.date import DateTrigger

pytestmark = pytest.mark.anyio


def noop() -> None:
    return None


def test_accepts_an_aware_datetime() -> None:
    run_time = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
    assert DateTrigger(run_time).run_time == run_time


def test_accepts_an_iso_8601_string() -> None:
    assert DateTrigger("2030-01-01T12:00:00Z").run_time == datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
    plus_two = timezone(timedelta(hours=2))
    assert DateTrigger("2030-01-01T12:00:00+02:00").run_time == datetime(2030, 1, 1, 12, 0, tzinfo=plus_two)


@pytest.mark.parametrize("timestamp", [1893499200.0, 1893499200])
def test_rejects_a_unix_timestamp(timestamp: float) -> None:
    """A caller holding a Unix timestamp has to convert it; DateTrigger will not."""
    with pytest.raises(TypeError):
        DateTrigger(timestamp)  # type: ignore[arg-type]


def test_reads_a_naive_datetime_as_local_time() -> None:
    """A naive run time is taken as local time, not as UTC."""
    naive = datetime(2030, 1, 1, 12, 0)
    run_time = DateTrigger(naive).run_time
    assert run_time.tzinfo is not None
    assert run_time.replace(tzinfo=None) == naive
    assert run_time.utcoffset() == naive.astimezone().utcoffset()


async def test_burst_of_one_shot_schedules_each_run_once_on_time() -> None:
    """192 date schedules, 20 ms apart: each runs exactly once, at its own time."""
    count, spacing = 192, timedelta(milliseconds=20)
    base = datetime.now(UTC) + timedelta(seconds=1)
    planned = {f"event_{n:03d}": base + spacing * n for n in range(count)}

    released: list[JobReleased] = []
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        for schedule_id, run_time in planned.items():
            await scheduler.add_schedule(noop, DateTrigger(run_time), id=schedule_id)
        await scheduler.start_in_background()
        with anyio.move_on_after((base + spacing * count - datetime.now(UTC)).total_seconds() + 5):
            while len(released) < count:
                await anyio.sleep(0.01)
        await anyio.sleep(0.2)

    assert Counter(event.schedule_id for event in released) == Counter(planned.keys())
    assert all(event.outcome is JobOutcome.success for event in released)
    assert all(event.scheduled_start == planned[event.schedule_id] for event in released)
    assert max(event.started_at - event.scheduled_start for event in released) < timedelta(seconds=0.5)


async def test_finished_one_shot_schedule_stays_listed_until_cleanup() -> None:
    """A date schedule that has run is not removed at once.

    It stays in ``get_schedules()`` with ``next_fire_time`` of None until the
    scheduler's periodic cleanup, 15 minutes apart by default, removes it and
    publishes ``ScheduleRemoved(finished=True)``.  A count of schedules is
    therefore not a count of chimes still to come.
    """
    released: list[JobReleased] = []
    removed: list[ScheduleRemoved] = []
    async with AsyncScheduler(cleanup_interval=timedelta(seconds=1)) as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        scheduler.subscribe(removed.append, ScheduleRemoved)
        await scheduler.add_schedule(noop, DateTrigger(datetime.now(UTC) + timedelta(seconds=0.2)), id="once")
        await scheduler.start_in_background()
        with anyio.fail_after(5):
            while not released:
                await anyio.sleep(0.01)

        if not removed:  # the cleanup has not come round yet
            lingering = await scheduler.get_schedules()
            if lingering:  # unless it ran between the two lines above
                assert [schedule.id for schedule in lingering] == ["once"]
                assert lingering[0].next_fire_time is None

        with anyio.fail_after(10):
            while not removed:
                await anyio.sleep(0.05)
        assert [(event.schedule_id, event.finished) for event in removed] == [("once", True)]
        assert await scheduler.get_schedules() == []
