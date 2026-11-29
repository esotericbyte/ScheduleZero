"""Shared pytest setup for the test bed.

Each test file belongs to exactly one tier, given by its directory, and every
test in it is marked with that tier:

1. ``tests/upstream``: pure APScheduler behaviour.  A failure can be reported
   upstream with the file itself as the reproduction.
2. ``tests/chimes``: the test bed's own pieces, alone or driving APScheduler.
   A failure points at the test bed first, APScheduler second.
3. ``tests/schedulezero``: ScheduleZero code running on APScheduler.  A failure
   points at ScheduleZero first and needs reducing before it says anything
   about APScheduler.
"""
from __future__ import annotations

from importlib import metadata
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).parent
TIER_OF_DIRECTORY = {"upstream": "upstream", "chimes": "testbed", "schedulezero": "schedulezero"}


def _version(distribution: str) -> str:
    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return "not installed"


def pytest_report_header() -> list[str]:
    return [
        f"under test: apscheduler {_version('apscheduler')}, anyio {_version('anyio')}, "
        f"schedule-zero {_version('schedule-zero')}"
    ]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        relative = Path(item.path).relative_to(TESTS_DIR)
        tier = TIER_OF_DIRECTORY.get(relative.parts[0])
        if tier is not None:
            item.add_marker(getattr(pytest.mark, tier))
