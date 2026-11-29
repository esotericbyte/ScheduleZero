"""The ding-dong clock runs two days of chimes on APScheduler in seconds, silently.

Tier: testbed.  APScheduler does the scheduling for real: every chime is a
``DateTrigger`` schedule at a real instant.  The compressed clock decides those
instants, the handler's pause between strikes is replaced by a no-op and the
player is silent, so a 48-hour plan plays in a four-second window.

This replaces the timing half of ``tests/test_ding_dong_pytest.py``, which
sleeps 45 s, 90 s and 180 s to watch 15 s and 60 s intervals, and of the 2-day
run in ``tests/DING_DONG_README.md``, which needs a server, a handler process
and two days.

A failure here points at the test bed first.  Before reporting one upstream,
reduce it to APScheduler alone; ``tests/upstream/test_date_trigger.py`` already
holds the plain 192-schedule burst.
"""
from __future__ import annotations

import threading
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from apscheduler import AsyncScheduler, JobOutcome

from schedule_zero_testbed.chime_plan import ChimeKind, bong_count, build_chime_plan
from schedule_zero_testbed.chime_runner import run_chime_plan
from schedule_zero_testbed.compressed_clock import CompressedClock
from schedule_zero_testbed.ding_dong import DingDongHandler
from schedule_zero_testbed.players import SilentPlayer
from schedule_zero_testbed.sounds import HOUR_BONG, QUARTER_CHIMES

pytestmark = pytest.mark.anyio

SIM_START = datetime(2025, 10, 28, 0, 0, tzinfo=UTC)


async def test_two_simulated_days_of_chimes_in_four_seconds() -> None:
    plan = build_chime_plan(SIM_START, hours=48)
    window_seconds = 4.0
    speedup = 48 * 3600 / window_seconds

    player = SilentPlayer()
    pauses: list[float] = []
    handler = DingDongHandler(player, sleep=pauses.append)

    async with AsyncScheduler() as scheduler:
        clock = CompressedClock.starting_soon(SIM_START, speedup, lead=timedelta(seconds=1))
        report = await run_chime_plan(scheduler, handler, plan, clock)

    # Every planned event ran exactly once, and nothing else did.
    assert report.missing == []
    assert report.unexpected_schedule_ids == []
    assert Counter(run.event.job_id for run in report.runs) == Counter(event.job_id for event in plan)
    assert all(run.outcome is JobOutcome.success for run in report.runs)

    # APScheduler fired each event at the real instant the clock gave it.
    assert all(run.scheduled_start == clock.to_real(run.event.at) for run in report.runs)
    assert report.max_lateness < timedelta(seconds=0.5)

    # The handler struck the right number of bongs and chimed the right quarters.
    expected_bongs = sum(bong_count(event.params["hour"]) for event in plan if event.kind is ChimeKind.HOUR_BONG)
    played = Counter(player.played)
    assert expected_bongs == 600
    assert played[HOUR_BONG] == expected_bongs
    assert [played[QUARTER_CHIMES[quarter]] for quarter in (1, 2, 3)] == [48, 48, 48]
    assert len(pauses) == expected_bongs - 48

    # The chime log has one line per event.
    log = handler.get_chime_log()
    assert log["entries"] == 192
    assert log["log"].count("HOUR BONG") == 48
    assert log["log"].count("QUARTER CHIME") == 144


async def test_chimes_ring_in_plan_order_when_spaced_apart() -> None:
    """Two simulated hours, 250 ms between events: the log follows the plan."""
    plan = build_chime_plan(SIM_START + timedelta(hours=12), hours=2)
    handler = DingDongHandler(SilentPlayer(), sleep=lambda _seconds: None)

    async with AsyncScheduler() as scheduler:
        clock = CompressedClock.starting_soon(SIM_START + timedelta(hours=12), speedup=3600, lead=timedelta(seconds=0.5))
        report = await run_chime_plan(scheduler, handler, plan, clock)

    assert [run.event.job_id for run in report.runs] == [event.job_id for event in plan]
    assert [line.split(" - ")[1] for line in handler.get_chime_log()["log"].splitlines()] == [
        "HOUR BONG (x12)",
        "QUARTER CHIME at :15",
        "QUARTER CHIME at :30",
        "QUARTER CHIME at :45",
        "HOUR BONG (x13)",
        "QUARTER CHIME at :15",
        "QUARTER CHIME at :30",
        "QUARTER CHIME at :45",
    ]


async def test_handler_runs_off_the_event_loop_thread() -> None:
    """The runner names the threadpool executor, so a striking clock cannot stall the scheduler."""
    threads: list[str] = []
    handler = DingDongHandler(SilentPlayer(), sleep=lambda _seconds: threads.append(threading.current_thread().name))
    plan = [event for event in build_chime_plan(SIM_START, hours=3) if event.kind is ChimeKind.HOUR_BONG][2:]

    async with AsyncScheduler() as scheduler:
        clock = CompressedClock.starting_soon(SIM_START + timedelta(hours=2), speedup=36000)
        report = await run_chime_plan(scheduler, handler, plan, clock)

    assert [run.outcome for run in report.runs] == [JobOutcome.success]
    assert threads and threading.current_thread().name not in threads
