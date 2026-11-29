"""DingDongHandler: clock chimes as a handler the test bed can schedule.

Ported from ``tests/ding_dong_handler.py``.  The handler keeps that file's
method contract (every method takes one ``params`` dict and returns a dict) so
it can be scheduled directly on APScheduler, registered with ScheduleZero's
local handler registry, or served over ZeroMQ (see ``ding_dong_zmq``).

What changed in the port:

1. Sounds are recordings of a real chiming clock, not ``winsound.Beep`` tones.
2. The player, the pause between strikes and the wall clock are injected, so a
   test can drive the handler on a compressed clock without audio or waiting.
3. The handler no longer subclasses ``ZMQHandlerBase`` and needs no server.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .chime_plan import bong_count
from .players import Player
from .sounds import HOUR_BONG, QUARTER_CHIMES, STRIKE_INTERVAL_S

Params = dict[str, Any] | None


class DingDongHandler:
    """Plays hour bongs and quarter chimes and keeps a chime log."""

    def __init__(
        self,
        player: Player,
        *,
        log_path: Path | None = None,
        mode: str = "TEST",
        strike_interval: float = STRIKE_INTERVAL_S,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.player = player
        self.log_path = log_path
        self.mode = mode
        self.strike_interval = strike_interval
        self._sleep = sleep
        self._now = now
        self._entries: list[str] = []
        self._lock = threading.Lock()

    def play_hour_bongs(self, params: Params = None) -> dict[str, Any]:
        """Strike the hour: one bong per hour on the 24-hour clock, 24 at midnight.

        ``params["hour"]`` defaults to the current UTC hour.
        """
        hour = (params or {}).get("hour")
        if hour is None:
            hour = self._now().hour
        hour = int(hour) % 24
        count = bong_count(hour)

        self._log(f"HOUR BONG (x{count})")
        for strike in range(count):
            self.player.play(HOUR_BONG)
            if strike < count - 1:
                self._sleep(self.strike_interval)
        self.player.wait()

        return self._result(type="hour_bong", bong_count=count, hour=hour)

    def play_quarter_chime(self, params: Params = None) -> dict[str, Any]:
        """Chime a quarter: ``params["quarter"]`` is 1 (:15), 2 (:30) or 3 (:45)."""
        quarter = int((params or {}).get("quarter", 1))
        if quarter not in QUARTER_CHIMES:
            raise ValueError(f"quarter must be 1, 2 or 3, got {quarter}")
        minute = quarter * 15

        self._log(f"QUARTER CHIME at :{minute:02d}")
        self.player.play(QUARTER_CHIMES[quarter])
        self.player.wait()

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
