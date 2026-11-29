"""How jobs are dispatched: how many at once, and how long each wait lasts.

The values come from the ``dispatch`` section of the configuration file and
from the environment, which wins::

    dispatch:
      max_running_jobs: 8        # SCHEDULEZERO_MAX_RUNNING_JOBS
      delivery_timeout: 10       # SCHEDULEZERO_DELIVERY_TIMEOUT, seconds
      delivery_attempts: 3       # SCHEDULEZERO_DELIVERY_ATTEMPTS
      max_job_duration: 3600     # SCHEDULEZERO_MAX_JOB_DURATION, seconds
      job_durations:             # seconds, by handler or by handler.method
        reports: 7200
        reports.build_monthly: 14400
"""
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MAX_RUNNING_JOBS = 8
DEFAULT_DELIVERY_TIMEOUT_S = 10.0
DEFAULT_DELIVERY_ATTEMPTS = 3
DEFAULT_MAX_JOB_DURATION_S = 3600.0


@dataclass(frozen=True)
class DispatchSettings:
    """The limits one server dispatches under."""

    # How many jobs the scheduler runs at once. Every schedule runs the one
    # task the server registers, and APScheduler limits running jobs per
    # task, so this is the limit for the whole server. APScheduler's own
    # default is 1, which runs every job one after another.
    max_running_jobs: int = DEFAULT_MAX_RUNNING_JOBS

    # How long a handler has to accept the connection and acknowledge a
    # request. It bounds the delivery and never the job.
    delivery_timeout: float = DEFAULT_DELIVERY_TIMEOUT_S

    # How many times a request that was not delivered is sent. A request
    # that was delivered is never sent again.
    delivery_attempts: int = DEFAULT_DELIVERY_ATTEMPTS

    # How long a job may run after its handler took it on. A job that has not
    # completed by then is recorded as abandoned.
    max_job_duration: float = DEFAULT_MAX_JOB_DURATION_S

    # ``max_job_duration`` for one handler (``"reports"``) or one method of
    # it (``"reports.build_monthly"``). The method's entry wins.
    job_durations: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.max_running_jobs, bool) or not isinstance(self.max_running_jobs, int):
            raise ValueError(f"max_running_jobs must be a whole number, got {self.max_running_jobs!r}")
        if self.max_running_jobs < 1:
            raise ValueError(f"max_running_jobs must be at least 1, got {self.max_running_jobs}")
        if isinstance(self.delivery_attempts, bool) or not isinstance(self.delivery_attempts, int):
            raise ValueError(f"delivery_attempts must be a whole number, got {self.delivery_attempts!r}")
        if self.delivery_attempts < 1:
            raise ValueError(f"delivery_attempts must be at least 1, got {self.delivery_attempts}")
        _require_seconds("delivery_timeout", self.delivery_timeout)
        _require_seconds("max_job_duration", self.max_job_duration)
        for target, seconds in self.job_durations.items():
            _require_seconds(f"job_durations[{target!r}]", seconds)

    def max_duration_for(self, handler_id: str, method_name: str) -> float:
        """How long a job of this handler method may run, in seconds."""
        for target in (f"{handler_id}.{method_name}", handler_id):
            if target in self.job_durations:
                return float(self.job_durations[target])
        return float(self.max_job_duration)

    @classmethod
    def from_config(
        cls,
        config: Mapping[str, Any] | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> "DispatchSettings":
        """Read the ``dispatch`` section of ``config``, then the environment.

        Raises:
            ValueError: a value is not a number, or is out of range.
        """
        section = (config or {}).get("dispatch") or {}
        if not isinstance(section, Mapping):
            raise ValueError("the 'dispatch' section of the configuration must be a mapping")
        unknown = set(section) - _CONFIG_KEYS
        if unknown:
            raise ValueError(
                f"unknown keys in the 'dispatch' section: {sorted(unknown)}; "
                f"known: {sorted(_CONFIG_KEYS)}"
            )
        environ = os.environ if environ is None else environ

        values: dict[str, Any] = {}
        for key, (variable, convert) in _SCALARS.items():
            if variable in environ:
                values[key] = _convert(variable, environ[variable], convert)
            elif key in section:
                values[key] = _convert(f"dispatch.{key}", section[key], convert)

        durations = section.get("job_durations") or {}
        if not isinstance(durations, Mapping):
            raise ValueError("dispatch.job_durations must map a handler or handler.method to seconds")
        values["job_durations"] = {
            str(target): _convert(f"dispatch.job_durations[{target!r}]", seconds, float)
            for target, seconds in durations.items()
        }
        return cls(**values)


def _require_seconds(name: str, value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number of seconds, got {value!r}")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number of seconds, got {value}")


def _whole_number(value: Any) -> int:
    if isinstance(value, bool) or isinstance(value, float) and not value.is_integer():
        raise ValueError(value)
    return int(value)


def _convert(name: str, value: Any, convert: Any) -> Any:
    try:
        if isinstance(value, bool):
            raise ValueError(value)
        return convert(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number, got {value!r}") from None


# Each setting's environment variable and the type it is read as.
_SCALARS = {
    "max_running_jobs": ("SCHEDULEZERO_MAX_RUNNING_JOBS", _whole_number),
    "delivery_timeout": ("SCHEDULEZERO_DELIVERY_TIMEOUT", float),
    "delivery_attempts": ("SCHEDULEZERO_DELIVERY_ATTEMPTS", _whole_number),
    "max_job_duration": ("SCHEDULEZERO_MAX_JOB_DURATION", float),
}
_CONFIG_KEYS = frozenset(_SCALARS) | {"job_durations"}
