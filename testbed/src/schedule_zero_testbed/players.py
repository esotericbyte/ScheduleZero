"""Sound players for the clock.

``play`` starts a sound and returns a ``concurrent.futures.Future`` that
completes when that sound has finished playing.  The future is the
play-completed signal: block on it with ``result()``, hook it with
``add_done_callback``, or await it from a coroutine through
``asyncio.wrap_future``.  The handler waits on it before starting the next
sound, so sounds never overlap.

``SilentPlayer`` plays nothing, records what it was asked to play and completes
at once, which is what the tests use.  ``CommandPlayer`` hands the file to a
command-line audio player found on the machine; such a player exits when
playback ends, and that exit is what completes the future.
"""
from __future__ import annotations

import shutil
import subprocess
import threading
from concurrent.futures import Future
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

    def play(self, sound: Path) -> Future[int]:
        """Start playing ``sound`` and return its completion.

        The future completes when the sound has finished playing.  Its result
        is the player's exit status: 0 when the sound played through.
        """


class SilentPlayer:
    """Plays nothing; remembers every sound it was asked to play."""

    audible = False

    def __init__(self) -> None:
        self.played: list[Path] = []

    def play(self, sound: Path) -> Future[int]:
        self.played.append(sound)
        finished: Future[int] = Future()
        finished.set_result(0)
        return finished


class CommandPlayer:
    """Plays sounds through a command-line audio player."""

    audible = True

    def __init__(self, command: tuple[str, ...]) -> None:
        self.command = command

    @classmethod
    def detect(cls) -> CommandPlayer | None:
        """The first known player installed on this machine, or None."""
        for command in PLAYER_COMMANDS:
            if shutil.which(command[0]):
                return cls(command)
        return None

    def play(self, sound: Path) -> Future[int]:
        process = subprocess.Popen(
            [*self.command, str(sound)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        finished: Future[int] = Future()
        # The command exits when playback ends; waiting on it is the only
        # completion signal a command-line player gives.
        threading.Thread(
            target=lambda: finished.set_result(process.wait()),
            name=f"playing-{sound.name}",
            daemon=True,
        ).start()
        return finished


def default_player() -> Player:
    """An audible player when the machine has one, otherwise a silent one."""
    return CommandPlayer.detect() or SilentPlayer()
