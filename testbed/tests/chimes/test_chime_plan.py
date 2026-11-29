"""The chime plan matches what ``tests/DING_DONG_README.md`` describes.

Tier: testbed.  Ported from the planning loop of ``tests/schedule_ding_dongs.py``;
no scheduler is involved.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from schedule_zero_testbed.chime_plan import ChimeKind, bong_count, build_chime_plan, next_whole_hour

START = datetime(2025, 10, 28, 0, 0, tzinfo=UTC)


def test_two_days_hold_192_events() -> None:
    plan = build_chime_plan(START)
    bongs = [event for event in plan if event.kind is ChimeKind.HOUR_BONG]
    chimes = [event for event in plan if event.kind is ChimeKind.QUARTER_CHIME]
    assert (len(plan), len(bongs), len(chimes)) == (192, 48, 144)
    assert len({event.job_id for event in plan}) == 192
    assert [event.at for event in plan] == sorted(event.at for event in plan)
    assert plan[-1].at == START + timedelta(hours=47, minutes=45)


def test_hour_bongs_fall_on_the_hour_and_carry_the_hour() -> None:
    bongs = [event for event in build_chime_plan(START, hours=24) if event.kind is ChimeKind.HOUR_BONG]
    assert all((event.at.minute, event.at.second) == (0, 0) for event in bongs)
    assert [event.params for event in bongs] == [{"hour": hour} for hour in range(24)]
    assert all(event.method == "play_hour_bongs" for event in bongs)


def test_quarter_chimes_fall_on_the_quarters() -> None:
    chimes = [event for event in build_chime_plan(START, hours=1) if event.kind is ChimeKind.QUARTER_CHIME]
    assert [(event.at.minute, event.params) for event in chimes] == [
        (15, {"quarter": 1}),
        (30, {"quarter": 2}),
        (45, {"quarter": 3}),
    ]
    assert all(event.method == "play_quarter_chime" for event in chimes)


def test_job_ids_keep_the_old_format() -> None:
    plan = build_chime_plan(datetime(2025, 10, 28, 13, 0, tzinfo=UTC), hours=1)
    assert [event.job_id for event in plan] == [
        "bong_20251028_1300",
        "chime_20251028_1315_q1",
        "chime_20251028_1330_q2",
        "chime_20251028_1345_q3",
    ]


@pytest.mark.parametrize(("hour", "bongs"), [(0, 24), (1, 1), (13, 13), (23, 23), (24, 24), (25, 1)])
def test_bong_count_is_the_hour_and_24_at_midnight(hour: int, bongs: int) -> None:
    assert bong_count(hour) == bongs


def test_next_whole_hour() -> None:
    assert next_whole_hour(datetime(2025, 10, 28, 13, 0, tzinfo=UTC)) == datetime(2025, 10, 28, 13, 0, tzinfo=UTC)
    assert next_whole_hour(datetime(2025, 10, 28, 13, 0, 1, tzinfo=UTC)) == datetime(2025, 10, 28, 14, 0, tzinfo=UTC)
    assert next_whole_hour(datetime(2025, 10, 28, 23, 59, tzinfo=UTC)) == datetime(2025, 10, 29, 0, 0, tzinfo=UTC)


def test_plan_needs_an_aware_whole_hour() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        build_chime_plan(datetime(2025, 10, 28, 0, 0))
    with pytest.raises(ValueError, match="whole hour"):
        build_chime_plan(datetime(2025, 10, 28, 0, 15, tzinfo=UTC))
