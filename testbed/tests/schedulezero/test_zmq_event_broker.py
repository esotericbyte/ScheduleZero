"""ScheduleZero: the ZMQEventBroker works as an APScheduler event broker.

Tier: schedulezero.  Ported from ``tests/test_zmq_event_broker.py``.  The old
tests bind fixed ports 15555 to 15560 and stop at "a schedule can be added";
these take free ports and run a job through a scheduler that uses the broker.

What belongs to whom: the broker is ScheduleZero's code, built on APScheduler's
``BaseExternalEventBroker``.  A failure here is ScheduleZero's, unless the same
steps fail with APScheduler's own local broker, which
``tests/upstream/test_date_trigger.py`` covers.
"""
from __future__ import annotations

import os
import socket
from datetime import UTC, datetime, timedelta

import anyio
import pytest

pytest.importorskip("schedule_zero")

from apscheduler import AsyncScheduler, JobOutcome, JobReleased  # noqa: E402
from apscheduler.datastores.memory import MemoryDataStore  # noqa: E402
from apscheduler.triggers.date import DateTrigger  # noqa: E402
from schedule_zero.zmq_event_broker import ZMQEventBroker  # noqa: E402

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"  # the broker uses zmq.asyncio


def free_tcp_address() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"tcp://127.0.0.1:{probe.getsockname()[1]}"


def noop() -> None:
    return None


async def test_single_instance_becomes_leader_and_runs_a_job() -> None:
    broker = ZMQEventBroker(free_tcp_address(), subscribe_addresses=[], instance_id="solo", heartbeat_interval=1)
    assert broker.is_leader is False, "leadership was claimed before the broker started"

    released: list[JobReleased] = []
    async with AsyncScheduler(data_store=MemoryDataStore(), event_broker=broker) as scheduler:
        assert scheduler.event_broker is broker
        scheduler.subscribe(released.append, JobReleased)
        await scheduler.add_schedule(noop, DateTrigger(datetime.now(UTC) + timedelta(seconds=0.3)), id="once")
        await scheduler.start_in_background()
        with anyio.fail_after(10):
            while not released or not broker.is_leader:
                await anyio.sleep(0.02)

        assert broker.get_alive_instances() == {}

    assert [(event.schedule_id, event.outcome) for event in released] == [("once", JobOutcome.success)]


async def test_two_instances_find_each_other_and_agree_on_one_leader() -> None:
    first_address, second_address = free_tcp_address(), free_tcp_address()
    first = ZMQEventBroker(first_address, subscribe_addresses=[second_address], instance_id="first", heartbeat_interval=1)
    second = ZMQEventBroker(second_address, subscribe_addresses=[first_address], instance_id="second", heartbeat_interval=1)
    # Both brokers live in this one process; give them the distinct PIDs two processes would have.
    object.__setattr__(first, "_pid", os.getpid() - 100)
    object.__setattr__(second, "_pid", os.getpid() + 100)

    async with (
        AsyncScheduler(data_store=MemoryDataStore(), event_broker=first),
        AsyncScheduler(data_store=MemoryDataStore(), event_broker=second),
    ):
        with anyio.fail_after(15):
            while "second" not in first.get_alive_instances() or "first" not in second.get_alive_instances():
                await anyio.sleep(0.05)
            while first.is_leader == second.is_leader:
                await anyio.sleep(0.05)

        assert first.is_leader, "the instance with the lower PID should lead"
        assert not second.is_leader
