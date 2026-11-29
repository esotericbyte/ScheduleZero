"""The players report when a sound has finished, and never play in tests.

Tier: testbed.  ``CommandPlayer`` is exercised with a stand-in command, a
short Python script, so no audio device is touched.
"""
from __future__ import annotations

import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from schedule_zero_testbed import players
from schedule_zero_testbed.players import CommandPlayer, SilentPlayer, default_player
from schedule_zero_testbed.sounds import HOUR_BONG

# Appends "start <sound>" to argv[1], waits argv[2] seconds, appends "end <sound>".
STAND_IN_PLAYER = (
    "import sys, time\n"
    "log, seconds, sound = sys.argv[1], float(sys.argv[2]), sys.argv[3]\n"
    "open(log, 'a').write('start ' + sound + '\\n')\n"
    "time.sleep(seconds)\n"
    "open(log, 'a').write('end ' + sound + '\\n')\n"
)


def stand_in(log: Path, seconds: float) -> CommandPlayer:
    return CommandPlayer((sys.executable, "-c", STAND_IN_PLAYER, str(log), str(seconds)))


def test_silent_player_records_completes_at_once_and_is_not_audible() -> None:
    player = SilentPlayer()
    first = player.play(HOUR_BONG)
    second = player.play(HOUR_BONG)
    assert first.done() and second.done()
    assert (first.result(), second.result()) == (0, 0)
    assert player.played == [HOUR_BONG, HOUR_BONG]
    assert player.audible is False


def test_command_player_runs_its_command_with_the_sound_path(tmp_path: Path) -> None:
    log = tmp_path / "played.txt"
    player = stand_in(log, 0)

    assert player.play(HOUR_BONG).result(timeout=30) == 0
    assert log.read_text().splitlines() == [f"start {HOUR_BONG}", f"end {HOUR_BONG}"]
    assert player.audible is True


def test_command_player_completes_only_when_its_command_exits(tmp_path: Path) -> None:
    log = tmp_path / "played.txt"
    playing_seconds = 0.5
    started = time.monotonic()

    finished = stand_in(log, playing_seconds).play(HOUR_BONG)

    assert not finished.done(), "play did not return while the sound was still playing"
    assert finished.result(timeout=30) == 0
    assert time.monotonic() - started >= playing_seconds
    assert log.read_text().splitlines()[-1] == f"end {HOUR_BONG}"


def test_completion_can_be_taken_as_a_callback(tmp_path: Path) -> None:
    called = threading.Event()
    finished = stand_in(tmp_path / "played.txt", 0.1).play(HOUR_BONG)
    finished.add_done_callback(lambda _finished: called.set())
    assert called.wait(timeout=30)


def test_command_player_reports_a_failed_command_by_its_exit_status() -> None:
    player = CommandPlayer((sys.executable, "-c", "import sys; sys.exit(3)"))
    assert player.play(HOUR_BONG).result(timeout=30) == 3


def test_detect_picks_the_first_installed_player(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}" if name in {"ffplay", "mpv"} else None)
    detected = CommandPlayer.detect()
    assert detected is not None
    assert detected.command[0] == "ffplay"


def test_default_player_is_silent_when_nothing_is_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert CommandPlayer.detect() is None
    assert isinstance(default_player(), SilentPlayer)


def test_no_listed_player_command_is_one_that_cannot_decode_ogg() -> None:
    assert "afplay" not in {command[0] for command in players.PLAYER_COMMANDS}
