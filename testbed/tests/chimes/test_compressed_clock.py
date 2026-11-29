"""The compressed clock maps simulated time onto real time and back.

Tier: testbed.  No scheduler is involved.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from schedule_zero_testbed.compressed_clock import CompressedClock

SIM_START = datetime(2025, 10, 28, 0, 0, tzinfo=UTC)
REAL_START = datetime(2026, 11, 29, 6, 0, tzinfo=UTC)


def test_a_simulated_day_fits_in_a_real_minute_at_1440x() -> None:
    clock = CompressedClock(sim_start=SIM_START, real_start=REAL_START, speedup=1440)
    assert clock.to_real(SIM_START) == REAL_START
    assert clock.to_real(SIM_START + timedelta(days=1)) == REAL_START + timedelta(minutes=1)
    assert clock.to_real(SIM_START + timedelta(minutes=15)) == REAL_START + timedelta(seconds=0.625)
    assert clock.real_duration(timedelta(hours=1)) == timedelta(seconds=2.5)


def test_to_sim_undoes_to_real() -> None:
    clock = CompressedClock(sim_start=SIM_START, real_start=REAL_START, speedup=1440)
    sim = SIM_START + timedelta(hours=13, minutes=45)
    assert clock.to_sim(clock.to_real(sim)) == sim


def test_speedup_of_one_is_real_time() -> None:
    clock = CompressedClock(sim_start=SIM_START, real_start=SIM_START, speedup=1.0)
    sim = SIM_START + timedelta(hours=5)
    assert clock.to_real(sim) == sim


def test_starting_soon_leaves_a_lead() -> None:
    now = REAL_START
    clock = CompressedClock.starting_soon(SIM_START, 60, lead=timedelta(seconds=2), now=now)
    assert clock.real_start == now + timedelta(seconds=2)


def test_rejects_a_bad_speedup_and_naive_times() -> None:
    with pytest.raises(ValueError, match="speedup"):
        CompressedClock(sim_start=SIM_START, real_start=REAL_START, speedup=0)
    with pytest.raises(ValueError, match="timezone-aware"):
        CompressedClock(sim_start=datetime(2025, 10, 28), real_start=REAL_START, speedup=1)
