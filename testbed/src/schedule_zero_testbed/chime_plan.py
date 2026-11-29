"""The clock's chime plan: hour bongs on the hour, quarter chimes between.

Ported from ``tests/schedule_ding_dongs.py``.  That script posted each event to
a running ScheduleZero server; this module only builds the plan, so the same
events can be scheduled on a bare APScheduler or through ScheduleZero.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

HOUR_BONG_METHOD = "play_hour_bongs"
QUARTER_CHIME_METHOD = "play_quarter_chime"


class ChimeKind(StrEnum):
    HOUR_BONG = "hour_bong"
    QUARTER_CHIME = "quarter_chime"


@dataclass(frozen=True)
class ChimeEvent:
    """One scheduled chime: when, which handler method, with which params."""

    at: datetime
    kind: ChimeKind
    method: str
    params: dict[str, Any]
    job_id: str


def bong_count(hour: int) -> int:
    """Bongs struck for an hour on the 24-hour clock; midnight strikes 24."""
    hour %= 24
    return 24 if hour == 0 else hour


def next_whole_hour(now: datetime) -> datetime:
    """The whole hour at or after ``now``."""
    floor = now.replace(minute=0, second=0, microsecond=0)
    return floor if floor == now else floor + timedelta(hours=1)


def build_chime_plan(start: datetime, hours: int = 48) -> list[ChimeEvent]:
    """Plan ``hours`` hours of chimes from the whole hour ``start``.

    Each hour has one hour bong at :00 and quarter chimes at :15, :30 and :45,
    so the default two days hold 48 bongs and 144 chimes: 192 events.
    """
    if start.tzinfo is None:
        raise ValueError("start must be timezone-aware")
    if start != start.replace(minute=0, second=0, microsecond=0):
        raise ValueError(f"start must be a whole hour, got {start.isoformat()}")

    plan: list[ChimeEvent] = []
    for offset in range(hours):
        base = start + timedelta(hours=offset)
        plan.append(
            ChimeEvent(
                at=base,
                kind=ChimeKind.HOUR_BONG,
                method=HOUR_BONG_METHOD,
                params={"hour": base.hour},
                job_id=f"bong_{base:%Y%m%d_%H%M}",
            )
        )
        for quarter in (1, 2, 3):
            at = base + timedelta(minutes=15 * quarter)
            plan.append(
                ChimeEvent(
                    at=at,
                    kind=ChimeKind.QUARTER_CHIME,
                    method=QUARTER_CHIME_METHOD,
                    params={"quarter": quarter},
                    job_id=f"chime_{at:%Y%m%d_%H%M}_q{quarter}",
                )
            )
    return plan
