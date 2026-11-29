"""The DingDongHandler keeps the method contract of ``tests/ding_dong_handler.py``.

Tier: testbed.  The handler is called directly with a silent player and a
recorded pause, so nothing here plays audio, waits, or involves a scheduler.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from schedule_zero_testbed.ding_dong import DingDongHandler
from schedule_zero_testbed.players import SilentPlayer
from schedule_zero_testbed.sounds import HOUR_BONG, QUARTER_CHIMES, STRIKE_INTERVAL_S

FIXED_NOW = datetime(2025, 10, 28, 17, 30, tzinfo=UTC)


class Rig:
    """A handler with a silent player, a recorded pause and a fixed clock."""

    def __init__(self, log_path: Path | None = None) -> None:
        self.player = SilentPlayer()
        self.pauses: list[float] = []
        self.handler = DingDongHandler(
            self.player, log_path=log_path, sleep=self.pauses.append, now=lambda: FIXED_NOW
        )


@pytest.mark.parametrize(("hour", "bongs"), [(1, 1), (13, 13), (23, 23), (0, 24)])
def test_hour_bongs_strike_once_per_hour_and_24_at_midnight(hour: int, bongs: int) -> None:
    rig = Rig()
    result = rig.handler.play_hour_bongs({"hour": hour})

    assert rig.player.played == [HOUR_BONG] * bongs
    assert rig.pauses == [STRIKE_INTERVAL_S] * (bongs - 1)
    assert result == {
        "status": "success",
        "type": "hour_bong",
        "bong_count": bongs,
        "hour": hour,
        "utc_time": FIXED_NOW.isoformat(),
        "audio_played": False,
    }


def test_hour_defaults_to_the_current_utc_hour() -> None:
    rig = Rig()
    assert rig.handler.play_hour_bongs()["hour"] == 17
    assert rig.handler.play_hour_bongs({})["bong_count"] == 17


@pytest.mark.parametrize("quarter", [1, 2, 3])
def test_quarter_chime_plays_that_quarters_recording(quarter: int) -> None:
    rig = Rig()
    result = rig.handler.play_quarter_chime({"quarter": quarter})

    assert rig.player.played == [QUARTER_CHIMES[quarter]]
    assert rig.pauses == []
    assert (result["type"], result["quarter"], result["minute"]) == ("quarter_chime", quarter, quarter * 15)


def test_quarter_defaults_to_the_first() -> None:
    assert Rig().handler.play_quarter_chime()["quarter"] == 1


@pytest.mark.parametrize("quarter", [0, 4, -1])
def test_quarter_outside_one_to_three_is_an_error(quarter: int) -> None:
    rig = Rig()
    with pytest.raises(ValueError, match="quarter must be 1, 2 or 3"):
        rig.handler.play_quarter_chime({"quarter": quarter})
    assert rig.player.played == []


def test_chime_log_records_each_chime_and_clears() -> None:
    rig = Rig()
    rig.handler.play_hour_bongs({"hour": 3})
    rig.handler.play_quarter_chime({"quarter": 2})

    log = rig.handler.get_chime_log()
    assert log["entries"] == 2
    assert log["log"].splitlines() == [
        f"[TEST] {FIXED_NOW.isoformat()} - HOUR BONG (x3)",
        f"[TEST] {FIXED_NOW.isoformat()} - QUARTER CHIME at :30",
    ]

    assert rig.handler.clear_log() == {"status": "success", "message": "Chime log cleared"}
    assert rig.handler.get_chime_log() == {"status": "success", "entries": 0, "log": ""}


def test_chime_log_file_is_written_and_removed_on_clear(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "chime_log.txt"
    rig = Rig(log_path=log_path)
    rig.handler.play_quarter_chime({"quarter": 3})

    assert log_path.read_text(encoding="utf-8") == f"[TEST] {FIXED_NOW.isoformat()} - QUARTER CHIME at :45\n"
    assert rig.handler.get_chime_log()["log_file"] == str(log_path)

    rig.handler.clear_log()
    assert not log_path.exists()
