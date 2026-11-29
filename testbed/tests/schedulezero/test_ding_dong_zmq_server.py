"""ScheduleZero: the ding-dong handler serves its methods over ZeroMQ.

Tier: schedulezero.  This is the process shape of the old
``tests/ding_dong_handler.py``: a ``ZMQHandlerBase`` that registers with the
server and answers its calls.  The test stands in for the server with a small
REP socket of its own that accepts the registration, then calls the handler
with ScheduleZero's ``ZMQClient``, the way ``JobExecutor`` does.  No
ScheduleZero server is started and no audio is played.

Nothing here involves APScheduler; a failure is ScheduleZero's ZeroMQ layer or
the test bed's adapter.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator

import pytest

pytest.importorskip("schedule_zero")

import zmq  # noqa: E402
from schedule_zero.zmq_client import ZMQClient  # noqa: E402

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
    chimes = DingDongHandler(player, sleep=lambda _seconds: None)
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
