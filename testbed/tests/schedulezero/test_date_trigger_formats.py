"""ScheduleZero: the API's date trigger accepts ISO strings and Unix timestamps.

Tier: schedulezero.  Ported from ``tests/test_date_trigger_formats.py``, which
posts the three formats to a running server and waits for a handler process to
write a file.  Here the API's own conversion is called directly and the
resulting trigger is run on a bare APScheduler, so no server is started.

What belongs to whom: APScheduler's ``DateTrigger`` takes a datetime or an ISO
string and refuses a number (``tests/upstream/test_date_trigger.py``).  Turning
a Unix timestamp into a UTC datetime is ScheduleZero's choice, made in the
API's schema: ``schedule_zero.web.schemas.DateTriggerSpec`` declares
``run_date`` a datetime, and ``to_trigger`` builds the trigger from it.  A
failure here is ScheduleZero's.

The trigger is validated as the ``trigger`` field of ``POST /api/schedule``
is, through the ``TriggerSpec`` union, so the web server is not needed.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import anyio
import pytest

pytest.importorskip("schedule_zero")

from apscheduler import AsyncScheduler, JobOutcome, JobReleased  # noqa: E402
from apscheduler.triggers.date import DateTrigger  # noqa: E402
from pydantic import TypeAdapter, ValidationError  # noqa: E402
from schedule_zero.web.schemas import TriggerSpec  # noqa: E402

pytestmark = pytest.mark.anyio


TRIGGER = TypeAdapter(TriggerSpec)


def parse_trigger(config: dict) -> DateTrigger:
    return TRIGGER.validate_python(config).to_trigger()


def noop() -> None:
    return None


def test_iso_string_with_offset_keeps_its_instant() -> None:
    trigger = parse_trigger({"type": "date", "run_date": "2030-01-01T12:00:00+00:00"})
    assert isinstance(trigger, DateTrigger)
    assert trigger.run_time == datetime(2030, 1, 1, 12, 0, tzinfo=UTC)


def test_naive_iso_string_is_local_time() -> None:
    """The old test sends ``datetime.now().isoformat()``: naive, so local time."""
    naive = datetime(2030, 1, 1, 12, 0)
    trigger = parse_trigger({"type": "date", "run_date": naive.isoformat()})
    assert trigger.run_time.replace(tzinfo=None) == naive
    assert trigger.run_time.utcoffset() == naive.astimezone().utcoffset()


@pytest.mark.parametrize("as_type", [float, int])
def test_unix_timestamp_is_read_as_utc(as_type: type) -> None:
    instant = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)
    trigger = parse_trigger({"type": "date", "run_date": as_type(instant.timestamp())})
    assert trigger.run_time == instant


def test_missing_or_wrongly_typed_run_date_is_refused() -> None:
    with pytest.raises(ValidationError) as missing:
        parse_trigger({"type": "date"})
    assert [(error["loc"], error["type"]) for error in missing.value.errors()] == [
        (("date", "run_date"), "missing")
    ]
    with pytest.raises(ValidationError) as wrong_type:
        parse_trigger({"type": "date", "run_date": ["2030-01-01"]})
    assert [(error["loc"], error["type"]) for error in wrong_type.value.errors()] == [
        (("date", "run_date"), "datetime_type")
    ]


async def test_all_three_formats_fire_at_the_same_instant() -> None:
    run_at = datetime.now(UTC) + timedelta(seconds=1)
    run_at = run_at.replace(microsecond=0)
    formats = {
        "iso": run_at.astimezone().replace(tzinfo=None).isoformat(),
        "float": run_at.timestamp(),
        "int": int(run_at.timestamp()),
    }

    released: list[JobReleased] = []
    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(released.append, JobReleased)
        for name, run_date in formats.items():
            await scheduler.add_schedule(noop, parse_trigger({"type": "date", "run_date": run_date}), id=name)
        await scheduler.start_in_background()
        with anyio.fail_after(10):
            while len(released) < 3:
                await anyio.sleep(0.02)

    assert {event.schedule_id for event in released} == set(formats)
    assert all(event.outcome is JobOutcome.success for event in released)
    assert all(event.scheduled_start == run_at for event in released)
