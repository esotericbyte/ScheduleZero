"""ScheduleZero: the ding-dong handler serves its methods over ZeroMQ.

Tier: schedulezero.  This is the process shape of the old
``tests/ding_dong_handler.py``: a ``ZMQHandlerBase`` that registers with the
server and takes its calls.  No audio is played and no HTTP server is started.

The first four tests stand in for the server with a small REP socket that
accepts the registration, and call the handler with ScheduleZero's
``ZMQClient``.  That is a direct call, without a run identity, and the handler
answers it with the result.

The rest call it the way the server does, through a server-shaped caller: the
server's own ``JobExecutor``, and its ``ZMQRegistrationServer`` with the
completion receiver.  A chime is then a job: acknowledged at once, struck in a
worker thread, and completed by the handler's report.  The sounds are given a
length, so a strike of several bongs outlasts the delivery timeout several
times over, which is what used to send it again.

Nothing here involves APScheduler; a failure is ScheduleZero's ZeroMQ layer or
the test bed's adapter.
"""
from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import Future
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("schedule_zero")

import zmq  # noqa: E402
from schedule_zero.dispatch_settings import DispatchSettings  # noqa: E402
from schedule_zero.handler_registry import RegistryManager  # noqa: E402
from schedule_zero.job_execution_log import JobExecutionLog  # noqa: E402
from schedule_zero.job_executor import JobExecutor  # noqa: E402
from schedule_zero.zmq_client import ZMQClient  # noqa: E402
from schedule_zero.zmq_registration_server import ZMQRegistrationServer  # noqa: E402

from schedule_zero_testbed.ding_dong import DingDongHandler  # noqa: E402
from schedule_zero_testbed.ding_dong_zmq import DEPLOY_MODE, TEST_MODE, DingDongZMQHandler  # noqa: E402
from schedule_zero_testbed.players import SilentPlayer  # noqa: E402
from schedule_zero_testbed.sounds import HOUR_BONG, QUARTER_CHIMES  # noqa: E402


def free_tcp_address() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"tcp://127.0.0.1:{probe.getsockname()[1]}"


class StandInRegistrationServer:
    """Answers every request with success and remembers what it was asked."""

    def __init__(self) -> None:
        self.address = free_tcp_address()
        self.requests: list[dict] = []
        self._stop = threading.Event()
        self._context = zmq.Context()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self) -> None:
        reply = self._context.socket(zmq.REP)
        reply.setsockopt(zmq.RCVTIMEO, 100)
        reply.setsockopt(zmq.LINGER, 0)
        reply.bind(self.address)
        try:
            while not self._stop.is_set():
                try:
                    request = json.loads(reply.recv_string())
                except zmq.Again:
                    continue
                self.requests.append(request)
                reply.send_string(json.dumps({"success": True, "message": "ok"}))
        finally:
            reply.close()

    def __enter__(self) -> StandInRegistrationServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._context.term()


@pytest.fixture
def served() -> Iterator[tuple[DingDongZMQHandler, SilentPlayer, StandInRegistrationServer, ZMQClient]]:
    player = SilentPlayer()
    chimes = DingDongHandler(player)
    with StandInRegistrationServer() as server:
        handler = DingDongZMQHandler(
            chimes,
            handler_id="ding-dong-test",
            handler_address=free_tcp_address(),
            server_address=server.address,
            registration_retry_interval=1,
        )
        handler.start()
        deadline = time.monotonic() + 10
        while not handler.is_registered and time.monotonic() < deadline:
            time.sleep(0.02)
        client = ZMQClient(handler.handler_address, timeout=5000)
        client.connect()
        try:
            yield handler, player, server, client
        finally:
            client.close()
            handler.stop()


def test_handler_registers_its_four_methods_and_ping(served) -> None:
    handler, _player, server, _client = served
    assert handler.is_registered
    registration = next(request for request in server.requests if request["method"] == "register")
    assert registration["params"]["handler_id"] == "ding-dong-test"
    assert registration["params"]["address"] == handler.handler_address
    assert sorted(registration["params"]["methods"]) == [
        "clear_log",
        "get_chime_log",
        "ping",
        "play_hour_bongs",
        "play_quarter_chime",
    ]


def test_job_calls_strike_and_chime(served) -> None:
    _handler, player, _server, client = served

    bongs = client.call("play_hour_bongs", {"hour": 3})
    assert (bongs["success"], bongs["type"], bongs["bong_count"]) == (True, "hour_bong", 3)

    chime = client.call("play_quarter_chime", {"quarter": 2})
    assert (chime["success"], chime["minute"]) == (True, 30)

    assert player.played == [HOUR_BONG] * 3 + [QUARTER_CHIMES[2]]
    assert client.call("get_chime_log")["entries"] == 2
    assert client.call("clear_log")["success"] is True
    assert client.call("get_chime_log")["entries"] == 0


def test_bad_quarter_comes_back_as_an_error_reply(served) -> None:
    _handler, player, _server, client = served
    reply = client.call("play_quarter_chime", {"quarter": 7})
    assert reply["success"] is False
    assert "quarter must be 1, 2 or 3" in reply["error"]
    assert player.played == []


def test_modes_keep_the_old_ids_and_ports() -> None:
    assert TEST_MODE == {"handler_id": "ding-dong-test", "handler_port": 4246, "server_port": 4242}
    assert DEPLOY_MODE == {"handler_id": "ding-dong-handler", "handler_port": 4245, "server_port": 4243}


# --- Through a server-shaped caller -----------------------------------------------

DELIVERY_TIMEOUT = 0.3
SOUND_SECONDS = 0.25


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"  # the registration server and the executor use asyncio and pyzmq's asyncio sockets


class TimedPlayer:
    """Plays nothing, and takes ``sound_seconds`` to do it."""

    audible = False

    def __init__(self, sound_seconds: float) -> None:
        self.sound_seconds = sound_seconds
        self.spans: list[tuple[Path, float, float]] = []

    def play(self, sound: Path) -> Future[int]:
        finished: Future[int] = Future()
        started = time.monotonic()

        def finish() -> None:
            self.spans.append((sound, started, time.monotonic()))
            finished.set_result(0)

        threading.Timer(self.sound_seconds, finish).start()
        return finished


class ServerShapedCaller:
    """The parts of a ScheduleZero server that send a job and learn how it ended."""

    def __init__(self, registry_path: Path) -> None:
        self.registry = RegistryManager(registry_path=str(registry_path))
        self.execution_log = JobExecutionLog(max_size=50)
        self.job_executor = JobExecutor(
            self.registry,
            execution_log=self.execution_log,
            settings=DispatchSettings(delivery_timeout=DELIVERY_TIMEOUT),
        )
        self.address = free_tcp_address()
        self.registration_server = ZMQRegistrationServer(
            address=self.address,
            registry=self.registry.registry,
            registry_lock=self.registry.lock,
            registry_path=self.registry.registry_path,
            save_registry_callback=self.registry.save,
            completion_receiver=self.job_executor.receive_completion,
        )

    async def run(self, method: str, params: dict, job_id: str) -> dict:
        """Run a job on the ding-dong handler, as a schedule of the server's would."""
        return await self.job_executor("ding-dong-test", method, params, job_id)

    def record_of(self, job_id: str) -> dict:
        (record,) = self.execution_log.get_by_job(job_id)
        return record


@asynccontextmanager
async def clock_behind_a_server(
    tmp_path: Path, **handler_options: object
) -> AsyncIterator[tuple[ServerShapedCaller, DingDongZMQHandler, TimedPlayer]]:
    caller = ServerShapedCaller(tmp_path / "handler_registry.yaml")
    caller.registration_server.start(asyncio.get_running_loop())
    player = TimedPlayer(SOUND_SECONDS)
    handler = DingDongZMQHandler(
        DingDongHandler(player),
        handler_id="ding-dong-test",
        handler_address=free_tcp_address(),
        server_address=caller.address,
        registration_retry_interval=1,
        **handler_options,
    )
    try:
        await asyncio.to_thread(handler.start)
        async with asyncio.timeout(15):
            while not handler.is_registered:
                await asyncio.sleep(0.02)
        yield caller, handler, player
    finally:
        await asyncio.to_thread(handler.stop)
        await caller.registration_server.stop()
        caller.job_executor.close()


def assert_played_end_to_end(player: TimedPlayer) -> None:
    for (_sound, _start, finished), (_next_sound, next_start, _next_end) in zip(player.spans, player.spans[1:]):
        assert next_start >= finished


@pytest.mark.anyio
async def test_the_handler_registers_as_one_that_acknowledges_and_reports(tmp_path: Path) -> None:
    async with clock_behind_a_server(tmp_path) as (caller, handler, _player):
        entry = caller.registry.registry["ding-dong-test"]
        assert entry["address"] == handler.handler_address
        assert entry["protocol"] == 2


@pytest.mark.anyio
async def test_an_hour_of_several_strikes_completes_through_a_server_shaped_caller(tmp_path: Path) -> None:
    """Five o'clock: five strikes of 0.25 s, four delivery timeouts long."""
    async with clock_behind_a_server(tmp_path) as (caller, _handler, player):
        started = time.monotonic()
        result = await caller.run("play_hour_bongs", {"hour": 5}, "five-o-clock")
        elapsed = time.monotonic() - started

        # The call returned when the last strike had ended, with the handler's result.
        assert (result["success"], result["type"], result["bong_count"]) == (True, "hour_bong", 5)
        assert elapsed >= 5 * SOUND_SECONDS > 4 * DELIVERY_TIMEOUT
        assert [sound for sound, _start, _end in player.spans] == [HOUR_BONG] * 5
        assert_played_end_to_end(player)

        # It was sent once and struck once.
        log = await caller.run("get_chime_log", {}, "read-the-log")
        assert log["entries"] == 1

        record = caller.record_of("five-o-clock")
        assert (record["status"], record["attempt_number"]) == ("success", 1)
        assert record["result"] == result
        assert record["duration_ms"] >= 5 * SOUND_SECONDS * 1000
        struck_for = datetime.fromisoformat(record["handler_ended_at"]) - datetime.fromisoformat(
            record["handler_started_at"]
        )
        assert struck_for.total_seconds() >= 5 * SOUND_SECONDS


@pytest.mark.anyio
async def test_a_quarter_due_during_a_strike_is_taken_at_once_and_rings_after(tmp_path: Path) -> None:
    """Both jobs are acknowledged while the clock strikes; neither is lost or sent again."""
    async with clock_behind_a_server(tmp_path) as (caller, _handler, player):
        strike = asyncio.create_task(caller.run("play_hour_bongs", {"hour": 4}, "four-o-clock"))
        await asyncio.sleep(2 * SOUND_SECONDS)
        quarter = await caller.run("play_quarter_chime", {"quarter": 1}, "quarter-past")
        bongs = await strike

        assert (bongs["bong_count"], quarter["minute"]) == (4, 15)
        assert [sound for sound, _start, _end in player.spans] == [HOUR_BONG] * 4 + [QUARTER_CHIMES[1]]
        assert_played_end_to_end(player)
        assert [caller.record_of(job)["attempt_number"] for job in ("four-o-clock", "quarter-past")] == [1, 1]


@pytest.mark.anyio
async def test_with_two_workers_the_log_is_read_while_the_clock_strikes(tmp_path: Path) -> None:
    async with clock_behind_a_server(tmp_path, max_workers=2) as (caller, _handler, player):
        strike = asyncio.create_task(caller.run("play_hour_bongs", {"hour": 6}, "six-o-clock"))
        await asyncio.sleep(2 * SOUND_SECONDS)
        log = await caller.run("get_chime_log", {}, "read-the-log")

        # The strike has been logged and is still going.
        assert log["entries"] == 1
        assert not strike.done() and len(player.spans) < 6
        assert (await strike)["bong_count"] == 6


@pytest.mark.anyio
async def test_a_bad_quarter_fails_the_job_with_the_handlers_error(tmp_path: Path) -> None:
    async with clock_behind_a_server(tmp_path) as (caller, _handler, player):
        with pytest.raises(RuntimeError, match="quarter must be 1, 2 or 3"):
            await caller.run("play_quarter_chime", {"quarter": 7}, "no-such-quarter")

        record = caller.record_of("no-such-quarter")
        assert (record["status"], record["attempt_number"]) == ("error", 1)
        assert player.spans == []
