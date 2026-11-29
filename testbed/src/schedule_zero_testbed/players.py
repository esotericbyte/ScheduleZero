"""Sound players for the clock.

A player starts a sound and returns at once, so overlapping strikes ring into
each other the way a real clock's do; ``wait`` blocks until everything started
has finished.  ``SilentPlayer`` plays nothing and records what it was asked to
play, which is what the tests use.  ``CommandPlayer`` hands the file to a
command-line audio player found on the machine.
"""
from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path
from typing import Protocol

# Command-line players that can decode Ogg Vorbis, in order of preference.
# The sound path is appended to the arguments.
PLAYER_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("paplay",),
    ("pw-play",),
    ("ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"),
    ("mpv", "--no-video", "--really-quiet"),
    ("ogg123", "-q"),
    ("play", "-q"),
    ("cvlc", "--play-and-exit", "--intf", "dummy"),
)


class Player(Protocol):
    audible: bool

    def play(self, sound: Path) -> None:
        """Start playing ``sound`` and return immediately."""

    def wait(self) -> None:
        """Block until every sound started so far has finished."""


class SilentPlayer:
    """Plays nothing; remembers every sound it was asked to play."""

    audible = False

    def __init__(self) -> None:
        self.played: list[Path] = []

    def play(self, sound: Path) -> None:
        self.played.append(sound)

    def wait(self) -> None:
        return None


class CommandPlayer:
    """Plays sounds through a command-line audio player."""

    audible = True

    def __init__(self, command: tuple[str, ...]) -> None:
        self.command = command
        self._running: list[subprocess.Popen[bytes]] = []
        self._lock = threading.Lock()

    @classmethod
    def detect(cls) -> CommandPlayer | None:
        """The first known player installed on this machine, or None."""
        for command in PLAYER_COMMANDS:
            if shutil.which(command[0]):
                return cls(command)
        return None

    def play(self, sound: Path) -> None:
        process = subprocess.Popen(
            [*self.command, str(sound)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with self._lock:
            self._running = [running for running in self._running if running.poll() is None]
            self._running.append(process)

    def wait(self) -> None:
        with self._lock:
            running, self._running = self._running, []
        for process in running:
            process.wait()


def default_player() -> Player:
    """An audible player when the machine has one, otherwise a silent one."""
    return CommandPlayer.detect() or SilentPlayer()
