"""A soundscape drives a full simulated day of chimes on APScheduler, silently.

Tier: testbed.  The same rig as ``test_ding_dong_on_compressed_clock.py``:
APScheduler schedules every chime of a day for real, on a compressed clock,
and the player is silent.  What is checked here is that each chime reaches the
soundscape's rules with its own simulated date and time, since the wall clock
during the test says something else entirely, and that the sounds played are
the ones the dry run lists.
"""
from __future__ import annotations

import logging
import textwrap
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from apscheduler import AsyncScheduler, JobOutcome

from schedule_zero_testbed.chime_plan import ChimeEvent, build_chime_plan
from schedule_zero_testbed.chime_runner import ChimeReport, run_chime_plan
from schedule_zero_testbed.compressed_clock import CompressedClock
from schedule_zero_testbed.ding_dong import DingDongHandler
from schedule_zero_testbed.players import SilentPlayer
from schedule_zero_testbed.sounds import HOUR_BONG, QUARTER_CHIMES
from schedule_zero_testbed.soundscape import (
    Chime,
    ChimeMoment,
    Soundscape,
    default_soundscape,
    find_soundscape,
    load_soundscape,
)

pytestmark = pytest.mark.anyio

EXAMPLE = "example_birds_whales_bells"


class Recorder:
    """Wraps a soundscape and keeps every chime it was asked for."""

    def __init__(self, scape: Soundscape) -> None:
        self.asked: list[Chime] = []
        original = scape.chime

        def chime(moment: ChimeMoment) -> Chime:
            result = original(moment)
            self.asked.append(result)
            return result

        scape.chime = chime  # type: ignore[method-assign]


async def run_day(
    scape: Soundscape, start: datetime, hours: int = 24, window_seconds: float = 3.0
) -> tuple[list[ChimeEvent], ChimeReport, SilentPlayer, Recorder]:
    plan = build_chime_plan(start, hours=hours)
    player = SilentPlayer()
    recorder = Recorder(scape)
    handler = DingDongHandler(player, soundscape=scape)
    async with AsyncScheduler() as scheduler:
        clock = CompressedClock.starting_soon(start, hours * 3600 / window_seconds, lead=timedelta(seconds=1))
        report = await run_chime_plan(scheduler, handler, plan, clock)
    return plan, report, player, recorder


def all_ran(plan: list[ChimeEvent], report: ChimeReport) -> bool:
    return (
        report.missing == []
        and report.unexpected_schedule_ids == []
        and len(report.runs) == len(plan)
        and all(run.outcome is JobOutcome.success for run in report.runs)
    )


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        # Midsummer, a Sunday: dawn chorus 03:00 to 05:15, the cuckoo on ten half
        # hours, the church bell at nine to noon, the nightingale on four
        # evening quarters, whales at 00:00 to 04:00 and at 22:00 and 23:00.
        (
            "2026-06-21",
            {"blackbird": 10, "cuckoo": 10, "church_bell": 4, "nightingale": 4, "whale_1": 3, "whale_2": 4,
             "quarter_2": 14, "sleigh_bells": 0},
        ),
        # Christmas Day, a Friday: sleigh bells before all 52 chimes from 08:00
        # to 20:45, the church bell after eleven hours, dawn chorus 07:15 to 09:30.
        (
            "2026-12-25",
            {"blackbird": 10, "cuckoo": 0, "church_bell": 11, "nightingale": 0, "whale_1": 4, "whale_2": 3,
             "quarter_2": 24, "sleigh_bells": 52},
        ),
    ],
)  # fmt: skip
async def test_a_simulated_day_of_the_example_plays_what_the_dry_run_lists(day: str, expected: dict[str, int]) -> None:
    start = datetime.fromisoformat(day).replace(tzinfo=UTC)
    scape = load_soundscape(find_soundscape(EXAMPLE))
    dry_run = load_soundscape(find_soundscape(EXAMPLE))

    plan, report, player, recorder = await run_day(scape, start)

    assert all_ran(plan, report)
    # Every chime reached the rules with its own simulated time, not the wall clock's.
    asked = sorted(recorder.asked, key=lambda chime: chime.moment.at)
    assert [chime.moment.at for chime in asked] == [event.at for event in plan]
    listed = [dry_run.chime(ChimeMoment.for_event(event)) for event in plan]
    assert [(chime.moment, chime.names) for chime in asked] == [(chime.moment, chime.names) for chime in listed]
    assert all(chime.rule_error is None for chime in asked)

    # The silent player was handed exactly those sounds.
    assert Counter(player.played) == Counter(path for chime in listed for path in chime.paths)
    names = Counter(name for chime in listed for name in chime.names)
    assert {name: names[name] for name in expected} == expected
    assert names["hour_bong"] == 300
    assert names["quarter_1"] == names["quarter_3"] == 24


async def test_a_simulated_day_of_the_default_is_the_clock_as_it_was() -> None:
    start = datetime(2026, 12, 25, tzinfo=UTC)

    plan, report, player, recorder = await run_day(default_soundscape(), start)

    assert all_ran(plan, report)
    assert Counter(player.played) == {HOUR_BONG: 300, QUARTER_CHIMES[1]: 24, QUARTER_CHIMES[2]: 24, QUARTER_CHIMES[3]: 24}
    assert sorted(chime.moment.at for chime in recorder.asked) == [event.at for event in plan]


async def test_a_day_with_a_broken_rule_loses_no_chime(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """From noon the rule loops forever on the hour and raises on the quarters."""
    path = tmp_path / "broken.yaml"
    path.write_text(
        textwrap.dedent(
            """
            soundscape: broken-after-noon
            sounds:
              bird: {file: bird_blackbird.ogg}
            rules:
              - name: breaks-at-noon
                lua: |
                  function(t)
                    if t.hour < 12 then return {after = "bird"} end
                    if t.event == "hour" then while true do end end
                    return {after = io.open("/etc/passwd"):read("a")}
                  end
            """
        ),
        encoding="utf-8",
    )
    scape = load_soundscape(path)
    start = datetime(2026, 6, 24, tzinfo=UTC)

    with caplog.at_level(logging.WARNING, logger="schedule_zero_testbed.soundscape"):
        plan, report, player, recorder = await run_day(scape, start)

    assert all_ran(plan, report)
    morning = [chime for chime in recorder.asked if chime.moment.at.hour < 12]
    afternoon = [chime for chime in recorder.asked if chime.moment.at.hour >= 12]
    assert len(morning) == len(afternoon) == 48
    assert all(chime.rule_error is None and chime.names[-1] == "bird" for chime in morning)
    assert all(chime.rule_error is not None and "bird" not in chime.names for chime in afternoon)

    # The afternoon played the clock's own sounds: 12 hours of strikes and their quarters.
    played = Counter(player.played)
    assert played[HOUR_BONG] == 300
    assert [played[QUARTER_CHIMES[quarter]] for quarter in (1, 2, 3)] == [24, 24, 24]
    assert played[scape.sounds["bird"].path] == 48

    # Each of the 48 failures was logged, with its cause.
    messages = [record.getMessage() for record in caplog.records]
    assert len(messages) == 48
    assert sum("instruction limit" in message for message in messages) == 12
    assert sum("global 'io'" in message for message in messages) == 36
