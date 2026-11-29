"""A compressed clock: a simulated timeline played back faster than real time.

APScheduler 4 has no injectable clock; its triggers and scheduler loop read the
real wall clock.  The test bed therefore never fakes time.  It maps each
simulated instant to a real instant at a fixed speed-up and hands APScheduler
real ``DateTrigger`` run times, so a simulated day can run in a few seconds
while APScheduler still does real scheduling work.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True)
class CompressedClock:
    """Maps simulated instants onto real ones.

    ``sim_start`` plays at ``real_start``; every real second covers
    ``speedup`` simulated seconds.
    """

    sim_start: datetime
    real_start: datetime
    speedup: float

    def __post_init__(self) -> None:
        if self.speedup <= 0:
            raise ValueError(f"speedup must be positive, got {self.speedup}")
        for name in ("sim_start", "real_start"):
            if getattr(self, name).tzinfo is None:
                raise ValueError(f"{name} must be timezone-aware")

    @classmethod
    def starting_soon(
        cls,
        sim_start: datetime,
        speedup: float,
        *,
        lead: timedelta = timedelta(seconds=0.5),
        now: datetime | None = None,
    ) -> CompressedClock:
        """Start the simulated timeline ``lead`` from now, leaving time to schedule."""
        real_now = now if now is not None else datetime.now(UTC)
        return cls(sim_start=sim_start, real_start=real_now + lead, speedup=speedup)

    def to_real(self, sim: datetime) -> datetime:
        """Real instant at which the simulated instant ``sim`` plays."""
        return self.real_start + (sim - self.sim_start) / self.speedup

    def to_sim(self, real: datetime) -> datetime:
        """Simulated instant that is playing at the real instant ``real``."""
        return self.sim_start + (real - self.real_start) * self.speedup

    def real_duration(self, sim_duration: timedelta) -> timedelta:
        """Real time taken by a simulated duration."""
        return sim_duration / self.speedup
