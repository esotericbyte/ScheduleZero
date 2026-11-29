"""DingDongHandler: clock chimes as a handler the test bed can schedule.

Ported from ``tests/ding_dong_handler.py``.  The handler keeps that file's
method contract (every method takes one ``params`` dict and returns a dict) so
it can be scheduled directly on APScheduler, registered with ScheduleZero's
local handler registry, or served over ZeroMQ (see ``ding_dong_zmq``).

What changed in the port:

1. Sounds are recordings of a real chiming clock, not ``winsound.Beep`` tones.
2. The player, the pause after each sound and the wall clock are injected, so a
   test can drive the handler on a compressed clock without audio or waiting.
3. The handler no longer subclasses ``ZMQHandlerBase`` and needs no server.
4. Which sounds a chime plays comes from a soundscape (see ``soundscape``).
   The default one is the quarters and one gong per strike; a settings file can
   add to that or replace it, by rules on the date and time of the chime.

Sounds play one at a time.  The handler starts a sound, waits for the player to
report that it has finished, and only then starts the next, so an hour of N
strikes is the strike recording N times end to end.  Calls made at the same
time queue: a quarter chime due while an hour is still striking rings after the
last strike.  Midnight's 24 strikes of an 8.5 s recording take 204 s, so a
scheduler must run these methods off its event loop (see ``chime_runner``).
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .chime_plan import bong_count
from .players import Player
from .soundscape import QUARTER_SLOTS, ChimeMoment, Soundscape, default_soundscape

Params = dict[str, Any] | None


class DingDongHandler:
    """Plays hour bongs and quarter chimes and keeps a chime log."""

    def __init__(
        self,
        player: Player,
        *,
        soundscape: Soundscape | None = None,
        log_path: Path | None = None,
        mode: str = "TEST",
        pause_after: float = 0.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """``pause_after`` is the silence, in seconds, left after every sound.

        ``soundscape`` decides the sounds of each chime; left out, it is the
        packaged default.
        """
        if pause_after < 0:
            raise ValueError(f"pause_after must not be negative, got {pause_after}")
        self.player = player
        self.soundscape = soundscape if soundscape is not None else default_soundscape()
        self.log_path = log_path
        self.mode = mode
        self.pause_after = pause_after
        self._sleep = sleep
        self._now = now
        self._entries: list[str] = []
        self._lock = threading.Lock()
        # Held from a chime's first sound to its last, so two chimes never mix.
        self._ringing = threading.Lock()

    def play_hour_bongs(self, params: Params = None) -> dict[str, Any]:
        """Strike the hour: one bong per hour on the 24-hour clock, 24 at midnight.

        ``params["hour"]`` defaults to the current UTC hour.  ``params["at"]``,
        when given, is the instant the chime was scheduled for; the soundscape's
        rules see that date and time instead of the wall clock's.
        """
        hour = (params or {}).get("hour")
        if hour is None:
            hour = self._now().hour
        hour = int(hour) % 24
        count = bong_count(hour)
        at = self._chime_time(params, hour=hour, minute=0)

        self._ring(f"HOUR BONG (x{count})", self.soundscape.chime(ChimeMoment.for_hour(at, count)).paths)

        return self._result(type="hour_bong", bong_count=count, hour=hour)

    def play_quarter_chime(self, params: Params = None) -> dict[str, Any]:
        """Chime a quarter: ``params["quarter"]`` is 1 (:15), 2 (:30) or 3 (:45).

        ``params["at"]`` is read as in ``play_hour_bongs``.
        """
        quarter = int((params or {}).get("quarter", 1))
        if quarter not in QUARTER_SLOTS:
            raise ValueError(f"quarter must be 1, 2 or 3, got {quarter}")
        minute = quarter * 15
        at = self._chime_time(params, minute=minute)

        self._ring(
            f"QUARTER CHIME at :{minute:02d}", self.soundscape.chime(ChimeMoment.for_quarter(at, quarter)).paths
        )

        return self._result(type="quarter_chime", quarter=quarter, minute=minute)

    def get_chime_log(self, params: Params = None) -> dict[str, Any]:
        """Return the chime log: one line per chime since the last clear."""
        with self._lock:
            entries = list(self._entries)
        result: dict[str, Any] = {
            "status": "success",
            "entries": len(entries),
            "log": "".join(f"{entry}\n" for entry in entries),
        }
        if self.log_path is not None:
            result["log_file"] = str(self.log_path)
        return result

    def clear_log(self, params: Params = None) -> dict[str, Any]:
        """Clear the chime log, and its file when one is kept."""
        with self._lock:
            self._entries.clear()
            if self.log_path is not None:
                self.log_path.unlink(missing_ok=True)
        return {"status": "success", "message": "Chime log cleared"}

    def _chime_time(self, params: Params, **on_the_clock: int) -> datetime:
        """The date and time a chime is for, which is what the soundscape's rules see.

        A scheduler passes the instant it scheduled as ``params["at"]``, in ISO
        8601; on a compressed clock that is the simulated time, which the wall
        clock cannot give.  Without it the chime is for now, moved to the hour
        or minute the call names.
        """
        at = (params or {}).get("at")
        if at is None:
            return self._now().replace(second=0, microsecond=0, **on_the_clock)
        return at if isinstance(at, datetime) else datetime.fromisoformat(str(at))

    def _ring(self, what: str, sounds: Sequence[Path]) -> None:
        """Log the chime, then play ``sounds`` one after another, each to its end."""
        with self._ringing:
            self._log(what)
            for sound in sounds:
                self.player.play(sound).result()
                if self.pause_after > 0:
                    self._sleep(self.pause_after)

    def _log(self, what: str) -> None:
        entry = f"[{self.mode}] {self._now().isoformat()} - {what}"
        with self._lock:
            self._entries.append(entry)
            if self.log_path is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as handle:
                    handle.write(f"{entry}\n")

    def _result(self, **fields: Any) -> dict[str, Any]:
        return {
            "status": "success",
            **fields,
            "utc_time": self._now().isoformat(),
            "audio_played": self.player.audible,
        }
