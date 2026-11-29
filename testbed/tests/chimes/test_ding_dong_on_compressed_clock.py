"""The ding-dong clock runs two days of chimes on APScheduler in seconds, silently.

Tier: testbed.  APScheduler does the scheduling for real: every chime is a
``DateTrigger`` schedule at a real instant.  The compressed clock decides those
instants and the player is silent: a silent sound completes at once, so the
handler never waits and a 48-hour plan plays in a four-second window.

The last two tests give the sounds a real length instead, a fraction of a
second each, to show that strikes play one after another and that a long strike
holds up no other job.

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
import time
from collections import Counter
from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from apscheduler import AsyncScheduler, JobOutcome, JobReleased
from apscheduler.triggers.date import DateTrigger

from schedule_zero_testbed.chime_plan import ChimeKind, bong_count, build_chime_plan
from schedule_zero_testbed.chime_runner import run_chime_plan, schedule_chime_plan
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
    started = time.monotonic()

    async with AsyncScheduler() as scheduler:
        clock = CompressedClock.starting_soon(SIM_START, speedup, lead=timedelta(seconds=1))
        report = await run_chime_plan(scheduler, handler, plan, clock)
    elapsed = time.monotonic() - started

    # The silent player completed every sound at once: 600 strikes of an 8.5 s
    # recording, 85 minutes played aloud, fitted in the window.
    assert elapsed < 15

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
    assert pauses == []

    # The chime log has one line per event.
    log = handler.get_chime_log()
    assert log["entries"] == 192
    assert log["log"].count("HOUR BONG") == 48
    assert log["log"].count("QUARTER CHIME") == 144


async def test_chimes_ring_in_plan_order_when_spaced_apart() -> None:
    """Two simulated hours, 250 ms between events: the log follows the plan."""
    plan = build_chime_plan(SIM_START + timedelta(hours=12), hours=2)
    handler = DingDongHandler(SilentPlayer())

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


class TimedPlayer:
    """Plays nothing, but each sound lasts ``sound_seconds`` of real time.

    Records the thread ``play`` was called on and when each sound started and
    finished, on the monotonic clock.
    """

    audible = False

    def __init__(self, sound_seconds: float) -> None:
        self.sound_seconds = sound_seconds
        self.threads: list[str] = []
        self.spans: list[tuple[Path, float, float]] = []

    def play(self, sound: Path) -> Future[int]:
        self.threads.append(threading.current_thread().name)
        finished: Future[int] = Future()
        started = time.monotonic()

        def finish() -> None:
            self.spans.append((sound, started, time.monotonic()))
            finished.set_result(0)

        threading.Timer(self.sound_seconds, finish).start()
        return finished


async def test_handler_runs_off_the_event_loop_thread() -> None:
    """The runner names the threadpool executor, so a striking clock cannot stall the scheduler."""
    player = TimedPlayer(sound_seconds=0.01)
    handler = DingDongHandler(player)
    plan = [event for event in build_chime_plan(SIM_START, hours=3) if event.kind is ChimeKind.HOUR_BONG][2:]

    async with AsyncScheduler() as scheduler:
        clock = CompressedClock.starting_soon(SIM_START + timedelta(hours=2), speedup=36000)
        report = await run_chime_plan(scheduler, handler, plan, clock)

    assert [run.outcome for run in report.runs] == [JobOutcome.success]
    assert len(player.threads) == 2
    assert threading.current_thread().name not in player.threads


def quick_job() -> None:
    """A job of some other kind, due while the clock is striking."""


async def test_a_job_due_during_a_long_strike_starts_on_time_and_no_sounds_overlap() -> None:
    """Four strikes of 0.4 s each take 1.6 s; the scheduler stays free throughout.

    A plain job and a quarter chime are both due 0.5 s into the strike.  Both
    start on time, because the strike is on a worker thread.  The plain job
    finishes at once; the quarter chime waits for the last strike and then
    rings, so no two sounds play together.
    """
    sound_seconds = 0.4
    player = TimedPlayer(sound_seconds)
    handler = DingDongHandler(player)
    four_o_clock = SIM_START + timedelta(hours=4)
    strike, quarter = build_chime_plan(four_o_clock, hours=1)[:2]
    # 15 simulated minutes, from the strike to the quarter, play in 0.5 s.
    speedup = 15 * 60 / 0.5

    released: dict[str, JobReleased] = {}
    released_at: dict[str, float] = {}

    def on_job_released(event: JobReleased) -> None:
        released[str(event.schedule_id)] = event
        released_at[str(event.schedule_id)] = time.monotonic()

    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(on_job_released, JobReleased)
        clock = CompressedClock.starting_soon(four_o_clock, speedup, lead=timedelta(seconds=0.5))
        await schedule_chime_plan(scheduler, handler, [strike, quarter], clock)
        await scheduler.add_schedule(quick_job, DateTrigger(clock.to_real(quarter.at)), id="quick")
        await scheduler.start_in_background()
        with anyio.fail_after(30):
            while len(released) < 3:
                await anyio.sleep(0.01)

    assert all(event.outcome is JobOutcome.success for event in released.values())
    strike_run, quarter_run, quick_run = released[strike.job_id], released[quarter.job_id], released["quick"]

    # The strike really was long: four sounds end to end, still going when the others fell due.
    assert [sound for sound, _start, _end in player.spans] == [HOUR_BONG] * 4 + [QUARTER_CHIMES[1]]
    strike_seconds = player.spans[3][2] - player.spans[0][1]
    assert strike_seconds >= 4 * sound_seconds
    assert quick_run.scheduled_start - strike_run.started_at < timedelta(seconds=4 * sound_seconds - 0.5)

    # Both jobs due during it started on time; on the event loop they would be about 1.1 s late.
    assert quick_run.started_at - quick_run.scheduled_start < timedelta(seconds=0.3)
    assert quarter_run.started_at - quarter_run.scheduled_start < timedelta(seconds=0.3)
    # The plain job also finished while the clock was still striking.
    assert released_at["quick"] < player.spans[3][2]

    # No sound started before the one before it had finished.
    for (_sound, _start, finished), (_next_sound, next_start, _next_end) in zip(player.spans, player.spans[1:]):
        assert next_start >= finished
