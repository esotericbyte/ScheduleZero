"""
The server as a process: ``python -m schedule_zero.server``.

Each test starts the real process in a scratch directory, on ports the
operating system has just handed out, so it shares nothing with the session
server of ``conftest.py`` and writes nothing into the repository.
"""
import ipaddress
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone

import psutil
import pytest
import requests
import yaml
import zmq

from schedule_zero.deployment_config import DEPLOYMENTS

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="these tests send POSIX signals"
)

HOST = "127.0.0.1"
START_TIMEOUT_S = 30
EXIT_TIMEOUT_S = 20


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def can_bind(port):
    """Whether a server could listen on the port now. With SO_REUSEADDR, as
    the server sets it, a connection that has just closed does not count as
    holding the port, and a listening socket does."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError:
            return False
    return True


class Server:
    """One server process, with its output in a file beside its data."""

    def __init__(self, directory, http_port, zmq_port, name="server", **env):
        self.http_port = http_port
        self.zmq_port = zmq_port
        self.url = f"http://{HOST}:{http_port}"
        self.log_path = directory / f"{name}.log"
        # The settings of whatever started pytest, or of an earlier test,
        # must not reach this server.
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("SCHEDULEZERO_")
        }
        environment.update(
            SCHEDULEZERO_PORT=str(http_port), SCHEDULEZERO_ZMQ_PORT=str(zmq_port), **env
        )
        with open(self.log_path, "w") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "schedule_zero.server"],
                cwd=directory,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
            )

    def log(self):
        return self.log_path.read_text()

    def wait_until_healthy(self):
        deadline = time.monotonic() + START_TIMEOUT_S
        while time.monotonic() < deadline:
            assert self.process.poll() is None, f"the server exited:\n{self.log()}"
            try:
                if requests.get(f"{self.url}/api/health", timeout=2).status_code == 200:
                    return
            except requests.RequestException:
                # Refused before the port is bound; unanswered between then
                # and the moment uvicorn starts serving.
                pass
            time.sleep(0.1)
        pytest.fail(f"the server did not become healthy:\n{self.log()}")

    def wait_for_exit(self):
        try:
            return self.process.wait(timeout=EXIT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            pytest.fail(f"the server did not exit:\n{self.log()}")

    def kill(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()


@contextmanager
def running_server(directory, **env):
    server = Server(directory, free_port(), free_port(), **env)
    try:
        server.wait_until_healthy()
        yield server
    finally:
        server.kill()


class SlowHandler(threading.Thread):
    """Stands where a handler process would: a ZeroMQ reply socket that
    answers a ping at once and takes ``seconds`` over any other request."""

    def __init__(self, seconds):
        super().__init__(daemon=True)
        self.seconds = seconds
        self.job_started = threading.Event()
        self.stopping = threading.Event()
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.REP)
        self.socket.setsockopt(zmq.LINGER, 0)
        port = self.socket.bind_to_random_port(f"tcp://{HOST}")
        self.address = f"tcp://{HOST}:{port}"

    def run(self):
        # The socket is used and closed by this thread only.
        while not self.stopping.is_set():
            if not self.socket.poll(100):
                continue
            request = self.socket.recv_json()
            if request["method"] != "ping":
                self.job_started.set()
                time.sleep(self.seconds)
            self.socket.send_json({"success": True, "message": "pong"})
        self.socket.close()
        self.context.term()

    def stop(self):
        self.stopping.set()
        self.join()


# --- Where it listens -----------------------------------------------------------

@pytest.mark.parametrize("profile", sorted(DEPLOYMENTS))
def test_every_profile_binds_loopback(profile):
    deployment = DEPLOYMENTS[profile]
    assert ipaddress.ip_address(deployment.http_host).is_loopback
    assert ipaddress.ip_address(deployment.zmq_host).is_loopback


def test_the_server_listens_on_loopback_only(tmp_path):
    """Asked of the running process: every listening socket it holds."""
    with running_server(tmp_path) as server:
        listening = [
            connection.laddr
            for connection in psutil.Process(server.process.pid).net_connections(kind="tcp")
            if connection.status == psutil.CONN_LISTEN
        ]
    assert {address.port for address in listening} == {server.http_port, server.zmq_port}
    assert all(ipaddress.ip_address(address.ip).is_loopback for address in listening)


# --- Serving ------------------------------------------------------------------

def test_health_answers_for_the_scheduler_and_the_store(tmp_path):
    with running_server(tmp_path) as server:
        response = requests.get(f"{server.url}/api/health", timeout=5)
    assert response.status_code == 200
    body = response.json()
    assert body.pop("checked_at")
    assert body == {
        "status": "ok",
        "service": "ScheduleZero",
        "scheduler": "started",
        "store": "ok",
        "schedules": [],
    }


def test_no_cors_header_is_sent(tmp_path):
    with running_server(tmp_path) as server:
        origin = {"Origin": "http://elsewhere.test"}
        answers = [
            requests.get(f"{server.url}/api/schedules", headers=origin, timeout=5),
            requests.options(
                f"{server.url}/api/schedule",
                headers={**origin, "Access-Control-Request-Method": "POST"},
                timeout=5,
            ),
        ]
    for response in answers:
        assert not [
            name for name in response.headers if name.lower().startswith("access-control-")
        ]


def test_handler_list_does_not_hold_up_other_requests(tmp_path):
    """A handler that does not answer costs the handler list its probe
    timeout. The probe waits in a worker thread, so the event loop goes on
    answering."""
    registry = {
        "silent": {"address": f"tcp://{HOST}:{free_port()}", "methods": ["anything"]}
    }
    (tmp_path / "handler_registry.yaml").write_text(yaml.safe_dump(registry))

    with running_server(tmp_path) as server:
        listed = {}

        def list_handlers():
            started = time.monotonic()
            listed["response"] = requests.get(f"{server.url}/api/handlers", timeout=30)
            listed["seconds"] = time.monotonic() - started

        listing = threading.Thread(target=list_handlers)
        listing.start()
        time.sleep(0.3)  # the probe is now waiting for the silent handler

        health_seconds = []
        while listing.is_alive() and len(health_seconds) < 5:
            started = time.monotonic()
            assert requests.get(f"{server.url}/api/health", timeout=5).status_code == 200
            health_seconds.append(time.monotonic() - started)
        listing.join()

    assert health_seconds, "the handler list answered before health could be asked"
    assert max(health_seconds) < 1.0
    assert listed["seconds"] > 1.5
    assert listed["response"].json()["handlers"] == [
        {
            "id": "silent",
            "address": registry["silent"]["address"],
            "methods": ["anything"],
            "status": "Disconnected",
            "protocol": 1,
            "runs_in_flight": 0,
        }
    ]


# --- Stopping -----------------------------------------------------------------

@pytest.mark.parametrize(
    "stop_signal", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"]
)
def test_signal_exits_zero_with_the_ports_released(tmp_path, stop_signal):
    with running_server(tmp_path) as server:
        assert not can_bind(server.http_port)
        assert not can_bind(server.zmq_port)

        server.process.send_signal(stop_signal)
        exit_code = server.wait_for_exit()
        log = server.log()

    assert exit_code == 0, log
    assert can_bind(server.http_port)
    assert can_bind(server.zmq_port)
    assert "Traceback" not in log
    # Each component said it had stopped, in the order they are stopped.
    stops = [
        log.index("Finished server process"),  # uvicorn
        log.index("Scheduler stopped"),
        log.index("ZMQ server stopped"),
        log.index("Server stopped"),
    ]
    assert stops == sorted(stops), log


def test_signal_during_a_request_lets_the_request_finish(tmp_path):
    """SIGTERM while the handler list is waiting on a silent handler: the
    request is answered, and then the process exits 0."""
    registry = {
        "silent": {"address": f"tcp://{HOST}:{free_port()}", "methods": ["anything"]}
    }
    (tmp_path / "handler_registry.yaml").write_text(yaml.safe_dump(registry))

    with running_server(tmp_path) as server:
        listed = {}

        def list_handlers():
            listed["response"] = requests.get(f"{server.url}/api/handlers", timeout=30)

        listing = threading.Thread(target=list_handlers)
        listing.start()
        time.sleep(0.3)
        server.process.send_signal(signal.SIGTERM)
        listing.join()
        exit_code = server.wait_for_exit()

    assert listed["response"].status_code == 200
    assert exit_code == 0, server.log()


def test_signal_during_a_scheduled_job_exits_zero(tmp_path):
    """SIGTERM while a job the scheduler started is still on its handler.
    The scheduler cancels the job, and the worker thread that is waiting
    for the handler is let finish before the handler's client is closed."""
    handler = SlowHandler(seconds=3)
    handler.start()
    try:
        registry = {"slow": {"address": handler.address, "methods": ["work"]}}
        (tmp_path / "handler_registry.yaml").write_text(yaml.safe_dump(registry))

        with running_server(tmp_path) as server:
            scheduled = requests.post(
                f"{server.url}/api/schedule",
                json={
                    "handler_id": "slow",
                    "job_method": "work",
                    "job_params": {},
                    "trigger": {
                        "type": "date",
                        "run_date": datetime.now(timezone.utc).isoformat(),
                    },
                },
                timeout=5,
            )
            assert scheduled.status_code == 201
            assert handler.job_started.wait(timeout=15), server.log()

            server.process.send_signal(signal.SIGTERM)
            exit_code = server.wait_for_exit()
    finally:
        handler.stop()

    assert exit_code == 0, server.log()
    assert "Traceback" not in server.log()


# --- Failing to start -----------------------------------------------------------

@pytest.mark.parametrize(
    "same_http, same_zmq",
    [(True, True), (True, False), (False, True)],
    ids=["both-ports", "http-port", "zmq-port"],
)
def test_second_instance_exits_non_zero(tmp_path, same_http, same_zmq):
    first_directory = tmp_path / "first"
    second_directory = tmp_path / "second"
    first_directory.mkdir()
    second_directory.mkdir()

    with running_server(first_directory) as first:
        second_http = first.http_port if same_http else free_port()
        second_zmq = first.zmq_port if same_zmq else free_port()
        second = Server(second_directory, second_http, second_zmq)
        try:
            exit_code = second.wait_for_exit()
        finally:
            second.kill()

        assert exit_code == 1, second.log()
        assert "Start failed" in second.log()
        # It stopped before its scheduler was started.
        assert "Scheduler started" not in second.log()
        # It let go of whichever port it did get.
        assert same_http or can_bind(second_http)
        assert same_zmq or can_bind(second_zmq)
        # The first instance is as it was.
        assert requests.get(f"{first.url}/api/health", timeout=5).status_code == 200


def test_second_instance_on_the_same_store_exits_non_zero(tmp_path):
    """The case of starting the server twice in one directory."""
    with running_server(tmp_path) as first:
        second = Server(tmp_path, first.http_port, first.zmq_port, name="second")
        try:
            exit_code = second.wait_for_exit()
        finally:
            second.kill()

        assert exit_code == 1, second.log()
        assert requests.get(f"{first.url}/api/health", timeout=5).status_code == 200


def test_unusable_store_exits_non_zero(tmp_path):
    missing = tmp_path / "no-such-directory" / "jobs.db"
    server = Server(
        tmp_path,
        free_port(),
        free_port(),
        SCHEDULEZERO_DATABASE_URL=f"sqlite+aiosqlite:///{missing}",
    )
    try:
        exit_code = server.wait_for_exit()
    finally:
        server.kill()

    assert exit_code == 1, server.log()
    assert can_bind(server.http_port)
    assert can_bind(server.zmq_port)
