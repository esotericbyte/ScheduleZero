"""The players start sounds without blocking and never play in tests.

Tier: testbed.  ``CommandPlayer`` is exercised with a stand-in command that
exits at once, so no audio device is touched.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from schedule_zero_testbed import players
from schedule_zero_testbed.players import CommandPlayer, SilentPlayer, default_player
from schedule_zero_testbed.sounds import HOUR_BONG


def test_silent_player_records_and_is_not_audible() -> None:
    player = SilentPlayer()
    player.play(HOUR_BONG)
    player.play(HOUR_BONG)
    player.wait()
    assert player.played == [HOUR_BONG, HOUR_BONG]
    assert player.audible is False


def test_command_player_runs_its_command_with_the_sound_path(tmp_path: Path) -> None:
    marker = tmp_path / "played.txt"
    script = "import sys; open(sys.argv[1], 'a').write(sys.argv[2] + '\\n')"
    player = CommandPlayer((sys.executable, "-c", script, str(marker)))

    player.play(HOUR_BONG)
    player.play(HOUR_BONG)
    player.wait()

    assert marker.read_text().splitlines() == [str(HOUR_BONG), str(HOUR_BONG)]
    assert player.audible is True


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
