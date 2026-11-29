"""The DingDongHandler keeps the method contract of ``tests/ding_dong_handler.py``.

Tier: testbed.  The handler is called directly with a silent player and a
recorded pause, so nothing here plays audio or involves a scheduler.  The
tests of sequencing use a player whose sounds finish only when the test says
so; they wait a tenth of a second at a time to see that nothing else starts.
"""
from __future__ import annotations

import queue
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

from schedule_zero_testbed.ding_dong import DingDongHandler
from schedule_zero_testbed.players import SilentPlayer
from schedule_zero_testbed.sounds import HOUR_BONG, QUARTER_CHIMES

FIXED_NOW = datetime(2025, 10, 28, 17, 30, tzinfo=UTC)


class Rig:
    """A handler with a silent player, a recorded pause and a fixed clock."""

    def __init__(self, log_path: Path | None = None, pause_after: float = 0.0) -> None:
        self.player = SilentPlayer()
        self.pauses: list[float] = []
        self.handler = DingDongHandler(
            self.player, log_path=log_path, pause_after=pause_after, sleep=self.pauses.append, now=lambda: FIXED_NOW
        )


class ManualPlayer:
    """Plays nothing; each sound stays unfinished until the test finishes it."""

    audible = False

    def __init__(self) -> None:
        self.started: queue.Queue[tuple[Path, Future[int]]] = queue.Queue()

    def play(self, sound: Path) -> Future[int]:
        finished: Future[int] = Future()
        self.started.put((sound, finished))
        return finished

    def next_started(self) -> tuple[Path, Future[int]]:
        return self.started.get(timeout=10)

    def assert_nothing_else_starts(self) -> None:
        with pytest.raises(queue.Empty):
            self.started.get(timeout=0.1)


@pytest.mark.parametrize(("hour", "bongs"), [(1, 1), (13, 13), (23, 23), (0, 24)])
def test_hour_bongs_strike_once_per_hour_and_24_at_midnight(hour: int, bongs: int) -> None:
    rig = Rig()
    result = rig.handler.play_hour_bongs({"hour": hour})

    assert rig.player.played == [HOUR_BONG] * bongs
    assert rig.pauses == []
    assert result == {
        "status": "success",
        "type": "hour_bong",
        "bong_count": bongs,
        "hour": hour,
        "utc_time": FIXED_NOW.isoformat(),
        "audio_played": False,
    }


def test_each_strike_starts_only_when_the_one_before_has_finished() -> None:
    player = ManualPlayer()
    handler = DingDongHandler(player)

    with ThreadPoolExecutor(max_workers=1) as pool:
        striking = pool.submit(handler.play_hour_bongs, {"hour": 3})
        for _strike in range(3):
            sound, finished = player.next_started()
            assert sound == HOUR_BONG
            player.assert_nothing_else_starts()
            assert not striking.done()
            finished.set_result(0)
        assert striking.result(timeout=10)["bong_count"] == 3

    assert player.started.empty()


def test_a_quarter_chime_called_during_a_strike_rings_after_the_last_strike() -> None:
    player = ManualPlayer()
    handler = DingDongHandler(player)

    with ThreadPoolExecutor(max_workers=2) as pool:
        striking = pool.submit(handler.play_hour_bongs, {"hour": 2})
        first_strike, first_finished = player.next_started()

        chiming = pool.submit(handler.play_quarter_chime, {"quarter": 1})
        player.assert_nothing_else_starts()
        first_finished.set_result(0)

        second_strike, second_finished = player.next_started()
        player.assert_nothing_else_starts()
        second_finished.set_result(0)

        chime, chime_finished = player.next_started()
        chime_finished.set_result(0)
        striking.result(timeout=10)
        chiming.result(timeout=10)

    assert [first_strike, second_strike, chime] == [HOUR_BONG, HOUR_BONG, QUARTER_CHIMES[1]]
    assert [line.split(" - ")[1] for line in handler.get_chime_log()["log"].splitlines()] == [
        "HOUR BONG (x2)",
        "QUARTER CHIME at :15",
    ]


def test_the_pause_follows_every_sound_and_is_zero_by_default() -> None:
    rig = Rig(pause_after=0.25)
    rig.handler.play_hour_bongs({"hour": 3})
    rig.handler.play_quarter_chime({"quarter": 2})
    assert rig.pauses == [0.25] * 4

    silent_gap = Rig()
    silent_gap.handler.play_hour_bongs({"hour": 3})
    assert silent_gap.pauses == []


def test_the_pause_comes_after_the_sound_has_finished() -> None:
    order: list[str] = []

    class OrderedPlayer(SilentPlayer):
        def play(self, sound: Path) -> Future[int]:
            order.append("sound")
            return super().play(sound)

    handler = DingDongHandler(OrderedPlayer(), pause_after=0.25, sleep=lambda _seconds: order.append("pause"))
    handler.play_hour_bongs({"hour": 2})
    assert order == ["sound", "pause", "sound", "pause"]


def test_a_negative_pause_is_an_error() -> None:
    with pytest.raises(ValueError, match="pause_after must not be negative"):
        DingDongHandler(SilentPlayer(), pause_after=-0.1)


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
