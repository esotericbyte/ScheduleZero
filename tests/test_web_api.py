"""
The FastAPI application, in process.

Every request goes through ``httpx.ASGITransport`` straight into the
application: no port is bound and no process is started. The scheduler is a
real APScheduler ``AsyncScheduler`` on its in-memory store, and the registry,
the executor and the execution log are the server's own classes. Only the
handler at the far end of ZeroMQ is replaced, by ``StubHandlerExchange``.
"""
import asyncio
import json
import sys
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from apscheduler import AsyncScheduler, CoalescePolicy, ConflictPolicy, RunState
from fastapi import FastAPI

from schedule_zero import cli_governor
from schedule_zero.handler_registry import RegistryManager
from schedule_zero.job_execution_log import JobExecutionLog
from schedule_zero.job_executor import JobExecutor
from schedule_zero.web.app import create_app
from schedule_zero.web.dependencies import JOB_EXECUTOR_TASK_ID, get_handler_probe
from schedule_zero.web.openapi import render_openapi
from schedule_zero.web.routers import health as health_router
from schedule_zero.web.schemas import HealthResponse, ScheduleHealth, ScheduleLastRun

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMITTED_OPENAPI = REPO_ROOT / "openapi.json"
# A recorded answer of /api/health that the interface's health panel is tested against.
HEALTH_FIXTURE = REPO_ROOT / "frontend" / "tests" / "fixtures" / "health.json"

LIVE_ADDRESS = "tcp://127.0.0.1:59001"
DEAD_ADDRESS = "tcp://127.0.0.1:59002"
CONFIG = {"instance_name": "In-process test", "version": "test"}

# Every route the application serves. A route added without a test here
# fails test_every_route_is_listed.
ROUTES = {
    ("GET", "/api/health"),
    ("GET", "/api/config"),
    ("GET", "/about.json"),
    ("GET", "/api/handlers"),
    ("GET", "/api/jobs"),
    ("POST", "/api/schedule"),
    ("POST", "/api/run_now"),
    ("GET", "/api/schedules"),
    ("DELETE", "/api/schedules/{schedule_id}"),
    ("POST", "/api/schedules/{schedule_id}/pause"),
    ("POST", "/api/schedules/{schedule_id}/resume"),
    ("POST", "/api/schedules/{schedule_id}/run"),
    ("GET", "/api/executions"),
    ("GET", "/api/executions/stats"),
    ("GET", "/api/executions/errors"),
    ("POST", "/api/executions/clear"),
}


class StubHandlerExchange:
    """Stands where the socket to a handler would: answers a few methods.

    It answers each request with the result, as a handler that sends no
    acknowledgement does, so no completion report is involved.
    """

    # What a request for ``hold`` waits on before it is answered, so that a
    # test can look at a run while it is in flight.
    gate: asyncio.Event | None = None

    def __init__(self, address):
        self.address = address

    async def send(self, message):
        self.request = message

    async def receive(self):
        method, params = self.request["method"], self.request["params"]
        if method == "fail":
            return {"success": False, "error": "boom"}
        if method == "hold":
            await StubHandlerExchange.gate.wait()
        return {"success": True, "method": method, "params": params}

    def close(self):
        pass


@dataclass
class Api:
    client: httpx.AsyncClient
    app: FastAPI
    scheduler: AsyncScheduler
    registry: RegistryManager
    execution_log: JobExecutionLog
    job_executor: JobExecutor


@asynccontextmanager
async def running_api(tmp_path):
    """The application over a real scheduler, for the length of one test."""
    registry = RegistryManager(registry_path=str(tmp_path / "handler_registry.yaml"))
    registry.registry["alpha"] = {
        "address": LIVE_ADDRESS,
        "methods": ["echo", "fail", "hold"],
        "client": None,
        "protocol": 2,
    }
    registry.registry["beta"] = {
        "address": DEAD_ADDRESS,
        "methods": ["echo"],
        "client": None,
    }
    execution_log = JobExecutionLog(max_size=50)
    # One attempt and no backoff, so a failing job fails at once.
    job_executor = JobExecutor(
        registry,
        execution_log=execution_log,
        max_retries=1,
        base_delay=0,
        connect=StubHandlerExchange,
    )

    async with AsyncScheduler() as scheduler:
        await scheduler.configure_task(JOB_EXECUTOR_TASK_ID, func=job_executor)
        app = create_app(
            scheduler=scheduler,
            registry=registry,
            job_executor=job_executor,
            execution_log=execution_log,
            config=CONFIG,
        )
        # No handler listens anywhere; the probe answers from the address.
        app.dependency_overrides[get_handler_probe] = lambda: (
            lambda address: address == LIVE_ADDRESS
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://schedulezero.test"
        ) as client:
            yield Api(client, app, scheduler, registry, execution_log, job_executor)


def job(**overrides):
    body = {"handler_id": "alpha", "job_method": "echo", "job_params": {"n": 1}}
    body.update(overrides)
    return body


def schedule(trigger, **overrides):
    return job(trigger=trigger, **overrides)


def checked(body):
    """The body without its ``checked_at``, which must be a UTC time of now."""
    body = dict(body)
    checked_at = datetime.fromisoformat(body.pop("checked_at"))
    assert checked_at.utcoffset() == timedelta(0)
    assert abs(datetime.now(timezone.utc) - checked_at) < timedelta(seconds=30)
    return body


def error_locations(response):
    return [tuple(error["loc"]) for error in response.json()["detail"]]


# --- The route table ----------------------------------------------------------

def described_routes(document):
    return {
        (method.upper(), path)
        for path, operations in document["paths"].items()
        for method in operations
    }


async def test_every_route_is_listed(tmp_path):
    # The application's own description of itself is the public way to ask
    # FastAPI what it serves; no route here is hidden from it.
    async with running_api(tmp_path) as api:
        served = described_routes(api.app.openapi())
    assert served == ROUTES


# --- Health and configuration ---------------------------------------------------

async def stopped(scheduler):
    async with asyncio.timeout(10):
        while scheduler.state is not RunState.stopped:
            await asyncio.sleep(0.01)


async def test_health(tmp_path):
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        response = await api.client.get("/api/health")
    assert response.status_code == 200
    assert checked(response.json()) == {
        "status": "ok",
        "service": "ScheduleZero",
        "scheduler": "started",
        "store": "ok",
        "schedules": [],
    }


async def test_health_is_503_before_the_scheduler_is_started(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.get("/api/health")
    assert response.status_code == 503
    assert checked(response.json()) == {
        "status": "unavailable",
        "service": "ScheduleZero",
        "scheduler": "stopped",
        "store": "ok",
        "schedules": [],
    }


async def test_health_turns_503_with_the_scheduler_stopped(tmp_path):
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        while_started = await api.client.get("/api/health")

        await api.scheduler.stop()
        await stopped(api.scheduler)
        after_stop = await api.client.get("/api/health")

    assert while_started.status_code == 200
    assert after_stop.status_code == 503
    assert checked(after_stop.json()) == {
        "status": "unavailable",
        "service": "ScheduleZero",
        "scheduler": "stopped",
        "store": "ok",
        "schedules": [],
    }


async def _store_raises(self):
    raise OSError("the store is gone")


async def _store_hangs(self):
    await asyncio.Event().wait()


@pytest.mark.parametrize("get_tasks", [_store_raises, _store_hangs], ids=["raises", "hangs"])
async def test_health_is_503_when_the_store_does_not_answer(tmp_path, monkeypatch, get_tasks):
    monkeypatch.setattr(health_router, "STORE_CHECK_TIMEOUT_S", 0.05)
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        monkeypatch.setattr(type(api.scheduler.data_store), "get_tasks", get_tasks)
        response = await api.client.get("/api/health")
    assert response.status_code == 503
    assert checked(response.json()) == {
        "status": "unavailable",
        "service": "ScheduleZero",
        "scheduler": "started",
        "store": "unreachable",
        "schedules": None,
    }


def test_the_health_panels_fixture_is_an_answer_of_this_api():
    """The interface's health panel is tested against a recorded answer of
    /api/health. It must be one this API can give: every field the schema
    has and no other, at every level."""
    recorded = json.loads(HEALTH_FIXTURE.read_text(encoding="utf-8"))
    HealthResponse.model_validate(recorded)
    assert set(recorded) == set(HealthResponse.model_fields)
    assert recorded["schedules"]
    for entry in recorded["schedules"]:
        assert set(entry) == set(ScheduleHealth.model_fields)
        if entry["last_run"] is not None:
            assert set(entry["last_run"]) == set(ScheduleLastRun.model_fields)


async def test_the_health_panels_fixture_has_the_shape_of_a_live_answer(tmp_path):
    recorded = json.loads(HEALTH_FIXTURE.read_text(encoding="utf-8"))
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "hours": 1, "start_time": "2099-01-01T00:00:00Z"}, job_id="w"),
        )
        live = (await api.client.get("/api/health")).json()
    assert set(live) == set(recorded)
    assert set(live["schedules"][0]) == set(recorded["schedules"][0])


async def test_config_is_served_as_given(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.get("/api/config")
    assert response.status_code == 200
    assert response.json() == CONFIG


async def test_no_cors_header_is_sent(tmp_path):
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        response = await api.client.get(
            "/api/health", headers={"Origin": "http://elsewhere.test"}
        )
    assert response.status_code == 200
    assert not [name for name in response.headers if name.startswith("access-control-")]


# --- Handlers -----------------------------------------------------------------

async def test_handlers_lists_the_registry_with_liveness(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.get("/api/handlers")
    assert response.status_code == 200
    assert checked(response.json()) == {
        "handlers": [
            {
                "id": "alpha",
                "address": LIVE_ADDRESS,
                "methods": ["echo", "fail", "hold"],
                "status": "Connected",
                "protocol": 2,
                "runs_in_flight": 0,
            },
            {
                "id": "beta",
                "address": DEAD_ADDRESS,
                "methods": ["echo"],
                "status": "Disconnected",
                "protocol": 1,
                "runs_in_flight": 0,
            },
        ]
    }


async def test_handler_probe_runs_off_the_event_loop_and_outside_the_lock(tmp_path):
    seen = []

    async with running_api(tmp_path) as api:

        def probe(address):
            seen.append(
                (threading.current_thread(), api.registry.lock.acquire(blocking=False))
            )
            if seen[-1][1]:
                api.registry.lock.release()
            return True

        api.app.dependency_overrides[get_handler_probe] = lambda: probe
        response = await api.client.get("/api/handlers")

    assert response.status_code == 200
    assert len(seen) == 2
    for thread, lock_was_free in seen:
        assert thread is not threading.current_thread()
        assert lock_was_free


async def test_a_silent_handler_with_a_run_in_flight_is_busy(tmp_path):
    # A handler that answers with the result serves one request at a time,
    # so a ping it cannot answer while it works does not make it dead.
    async with running_api(tmp_path) as api:
        api.job_executor.runs.open("run-on-beta", "beta")
        busy = await api.client.get("/api/handlers")
        api.job_executor.runs.release("run-on-beta")
        released = await api.client.get("/api/handlers")

    beta = {handler["id"]: handler for handler in busy.json()["handlers"]}["beta"]
    assert (beta["status"], beta["runs_in_flight"]) == ("Busy", 1)
    beta = {handler["id"]: handler for handler in released.json()["handlers"]}["beta"]
    assert (beta["status"], beta["runs_in_flight"]) == ("Disconnected", 0)


async def test_handlers_are_probed_at_once_and_not_in_turn(tmp_path):
    both_probing = threading.Barrier(2, timeout=5)

    async with running_api(tmp_path) as api:

        def probe(address):
            # Each probe waits for the other; probed in turn, this times out.
            both_probing.wait()
            return True

        api.app.dependency_overrides[get_handler_probe] = lambda: probe
        response = await api.client.get("/api/handlers")

    assert [handler["status"] for handler in response.json()["handlers"]] == [
        "Connected",
        "Connected",
    ]


# --- Jobs ---------------------------------------------------------------------

async def until(condition, within=10):
    async with asyncio.timeout(within):
        while not (value := condition()):
            await asyncio.sleep(0.02)
    return value


async def test_jobs_of_an_empty_store(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.get("/api/jobs")
    assert response.status_code == 200
    assert response.json() == {"jobs": [], "count": 0}


async def test_a_job_nobody_has_taken_is_pending(tmp_path):
    async with running_api(tmp_path) as api:
        job_id = await api.scheduler.add_job(
            JOB_EXECUTOR_TASK_ID, args=["alpha", "echo", {}, "by-hand"]
        )
        response = await api.client.get("/api/jobs")

    assert response.status_code == 200
    (listed,) = response.json()["jobs"]
    assert listed["id"] == str(job_id)
    assert (listed["task_id"], listed["schedule_id"]) == (JOB_EXECUTOR_TASK_ID, None)
    assert listed["manual_run_of"] is None
    assert (listed["handler_id"], listed["method_name"]) == ("alpha", "echo")
    assert (listed["state"], listed["acquired_by"], listed["in_flight"]) == ("pending", None, False)
    assert (listed["attempt_number"], listed["dispatched_at"]) == (None, None)


async def test_a_run_started_by_hand_names_its_schedule(tmp_path):
    async with running_api(tmp_path) as api:
        await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "hours": 1, "start_time": "2099-01-01T00:00:00Z"}, job_id="hourly"),
        )
        queued = (await api.client.post("/api/schedules/hourly/run")).json()
        response = await api.client.get("/api/jobs")

    (listed,) = response.json()["jobs"]
    assert listed["id"] == queued["job_id"]
    assert (listed["schedule_id"], listed["manual_run_of"]) == (None, "hourly")
    assert (listed["handler_id"], listed["state"]) == ("alpha", "pending")


async def test_a_job_in_flight_carries_its_run_identity_and_dispatch_state(tmp_path):
    StubHandlerExchange.gate = asyncio.Event()
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        response = await api.client.post(
            "/api/schedule",
            json=schedule(
                {
                    "type": "date",
                    "run_date": (datetime.now(timezone.utc) + timedelta(seconds=0.1)).isoformat(),
                },
                job_id="held",
                job_method="hold",
            ),
        )
        assert response.status_code == 201
        (record,) = await until(lambda: api.execution_log.get_by_job("held"))

        in_flight = await api.client.get("/api/jobs")
        handlers = await api.client.get("/api/handlers")

        StubHandlerExchange.gate.set()
        await until(lambda: api.execution_log.get_by_job("held")[0]["status"] == "success")
        async with asyncio.timeout(10):
            while (after := (await api.client.get("/api/jobs")).json())["count"]:
                await asyncio.sleep(0.02)
        identity = api.scheduler.identity

    (job,) = in_flight.json()["jobs"]
    assert job["id"] == record["run_id"]
    assert (job["schedule_id"], job["manual_run_of"]) == ("held", None)
    assert (job["handler_id"], job["method_name"]) == ("alpha", "hold")
    assert (job["state"], job["in_flight"]) == ("running", True)
    assert (job["attempt_number"], job["max_attempts"]) == (1, 1)
    assert job["acquired_by"] == identity
    assert datetime.fromisoformat(job["dispatched_at"]) == datetime.fromisoformat(record["started_at"])

    alpha = {handler["id"]: handler for handler in handlers.json()["handlers"]}["alpha"]
    assert (alpha["status"], alpha["runs_in_flight"]) == ("Connected", 1)
    assert after == {"jobs": [], "count": 0}


# --- Each schedule's last outcome, in the health check ---------------------------------

async def test_health_gives_each_schedules_last_outcome(tmp_path):
    soon = (datetime.now(timezone.utc) + timedelta(seconds=0.1)).isoformat()
    # Fires once soon and then not for an hour, so the schedule stays in the store.
    hourly = {"type": "interval", "hours": 1, "start_time": soon}
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        for body in (
            schedule(hourly, job_id="works"),
            schedule(hourly, job_id="breaks", job_method="fail"),
            schedule({"type": "interval", "hours": 1, "start_time": "2099-01-01T00:00:00Z"}, job_id="waits"),
        ):
            assert (await api.client.post("/api/schedule", json=body)).status_code == 201

        def ended(job_id):
            records = api.execution_log.get_by_job(job_id)
            return records and records[0]["status"] not in ("running", "retry")

        await until(lambda: ended("works") and ended("breaks"))
        response = await api.client.get("/api/health")
        runs = {job_id: api.execution_log.get_by_job(job_id)[0] for job_id in ("works", "breaks")}

    assert response.status_code == 200
    schedules = checked(response.json())["schedules"]
    assert [entry["id"] for entry in schedules] == ["breaks", "waits", "works"]
    by_id = {entry["id"]: entry for entry in schedules}

    assert by_id["waits"]["last_run"] is None
    assert by_id["waits"]["next_fire_time"].startswith("2099-01-01T00:00:00")
    for job_id, status in (("works", "success"), ("breaks", "error")):
        last_run = by_id[job_id]["last_run"]
        assert last_run["status"] == status
        assert last_run["run_id"] == runs[job_id]["run_id"]
        assert datetime.fromisoformat(last_run["started_at"]) == datetime.fromisoformat(
            runs[job_id]["started_at"]
        )
        assert by_id[job_id]["next_fire_time"] is not None
    assert by_id["works"]["last_run"]["error"] is None
    assert "boom" in by_id["breaks"]["last_run"]["error"]


# --- Scheduling ---------------------------------------------------------------

async def test_schedule_interval_then_list(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "minutes": 30}, job_id="every-30"),
        )
        assert response.status_code == 201
        assert response.json() == {"status": "success", "job_id": "every-30"}

        listed = await api.client.get("/api/schedules")
        stored = await api.scheduler.get_schedule("every-30")

    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 1
    (entry,) = body["schedules"]
    assert set(entry) == {
        "id", "next_fire_time", "last_fire_time", "paused", "trigger", "args",
        "misfire_grace_time", "coalesce",
    }
    assert entry["id"] == "every-30"
    assert (entry["paused"], entry["last_fire_time"]) == (False, None)
    assert (entry["misfire_grace_time"], entry["coalesce"]) == (None, "latest")
    assert entry["args"] == ["alpha", "echo", {"n": 1}, "every-30"]
    assert entry["trigger"] == str(stored.trigger)
    assert entry["trigger"].startswith("IntervalTrigger(")
    assert datetime.fromisoformat(entry["next_fire_time"]) == stored.next_fire_time
    assert stored.task_id == JOB_EXECUTOR_TASK_ID
    assert stored.trigger.minutes == 30


RUN_AT = datetime(2031, 5, 6, 7, 8, 9, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "run_date",
    [RUN_AT.isoformat(), "2031-05-06T07:08:09Z", RUN_AT.timestamp(), int(RUN_AT.timestamp())],
    ids=["iso-offset", "iso-z", "unix-float", "unix-int"],
)
async def test_schedule_date_accepts_iso_and_unix(tmp_path, run_date):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule({"type": "date", "run_date": run_date}, job_id="once"),
        )
        assert response.status_code == 201, response.text
        stored = await api.scheduler.get_schedule("once")
    assert stored.trigger.run_time == RUN_AT
    assert stored.next_fire_time == RUN_AT


async def test_schedule_date_without_offset_is_local_time(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule(
                {"type": "date", "run_date": "2031-05-06T07:08:09"}, job_id="naive"
            ),
        )
        assert response.status_code == 201, response.text
        stored = await api.scheduler.get_schedule("naive")
    assert stored.trigger.run_time == datetime(2031, 5, 6, 7, 8, 9).astimezone()


async def test_schedule_cron(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule(
                {"type": "cron", "hour": "1-23", "minute": 35, "timezone": "UTC"},
                job_id="hourly",
            ),
        )
        assert response.status_code == 201, response.text
        stored = await api.scheduler.get_schedule("hourly")
    assert str(stored.trigger).startswith("CronTrigger(")
    assert "hour='1-23'" in str(stored.trigger)
    assert "minute='35'" in str(stored.trigger)
    assert stored.next_fire_time.minute == 35
    assert stored.next_fire_time.utcoffset() == timedelta(0)


async def test_schedule_without_job_id_generates_one(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 1})
        )
        assert response.status_code == 201
        job_id = response.json()["job_id"]
        assert job_id.startswith("alpha_echo_")
        stored = await api.scheduler.get_schedule(job_id)
    # The generated id is also the job id the executor is called with.
    assert stored.args[3] == job_id


async def test_schedule_same_id_twice_keeps_the_first(tmp_path):
    """As on the Tornado server: APScheduler's default conflict policy is to
    leave the existing schedule alone, and the second request is not refused."""
    async with running_api(tmp_path) as api:
        first = await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 1}, job_id="dup")
        )
        second = await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 2}, job_id="dup")
        )
        stored = await api.scheduler.get_schedules()
    assert (first.status_code, second.status_code) == (201, 201)
    assert [(s.id, s.trigger.hours) for s in stored] == [("dup", 1)]


async def test_schedule_unknown_handler_is_404(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "hours": 1}, handler_id="nobody"),
        )
        assert await api.scheduler.get_schedules() == []
    assert response.status_code == 404
    assert response.json() == {"detail": "Handler 'nobody' not registered."}


async def test_schedule_unknown_method_is_400(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "hours": 1}, job_method="nope"),
        )
    assert response.status_code == 400
    assert response.json() == {
        "detail": "Method 'nope' not exposed by handler 'alpha'."
    }


@pytest.mark.parametrize(
    "trigger, location",
    [
        ({"type": "interval", "seconds": -5}, ("body", "trigger", "interval", "seconds")),
        ({"type": "interval", "seconds": "soon"}, ("body", "trigger", "interval", "seconds")),
        ({"type": "interval", "fortnights": 1}, ("body", "trigger", "interval", "fortnights")),
        ({"type": "interval"}, ("body", "trigger", "interval")),
        ({"type": "date"}, ("body", "trigger", "date", "run_date")),
        ({"type": "date", "run_date": "next tuesday"}, ("body", "trigger", "date", "run_date")),
        ({"type": "cron", "minute": "99"}, ("body", "trigger", "cron")),
        ({"type": "cron", "timezone": "Mars/Olympus"}, ("body", "trigger", "cron", "timezone")),
        ({"type": "weekly"}, ("body", "trigger")),
        ({"minutes": 5}, ("body", "trigger")),
        ("every minute", ("body", "trigger")),
    ],
    ids=[
        "negative-seconds", "seconds-not-a-number", "unknown-field", "zero-interval",
        "date-without-run-date", "date-not-a-date", "cron-out-of-range",
        "cron-unknown-timezone", "unknown-type", "no-type", "not-an-object",
    ],
)
async def test_malformed_trigger_is_422_naming_the_field(tmp_path, trigger, location):
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/schedule", json=schedule(trigger))
        assert await api.scheduler.get_schedules() == []
    assert response.status_code == 422, response.text
    assert error_locations(response) == [location]
    assert response.json()["detail"][0]["msg"]


async def test_negative_seconds_says_what_is_wrong(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "seconds": -5})
        )
    (error,) = response.json()["detail"]
    assert error["type"] == "greater_than_equal"
    assert error["msg"] == "Input should be greater than or equal to 0"
    assert error["input"] == -5


@pytest.mark.parametrize("missing", ["handler_id", "job_method", "job_params", "trigger"])
async def test_schedule_missing_field_is_422(tmp_path, missing):
    body = schedule({"type": "interval", "hours": 1})
    del body[missing]
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/schedule", json=body)
    assert response.status_code == 422
    assert error_locations(response) == [("body", missing)]


async def test_schedule_job_params_must_be_an_object(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "hours": 1}, job_params=[1, 2]),
        )
    assert response.status_code == 422
    assert error_locations(response) == [("body", "job_params")]


async def test_schedule_settings_are_stored_as_given(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule(
                {"type": "interval", "hours": 1},
                job_id="tuned",
                misfire_grace_time=90,
                coalesce="all",
                conflict_policy="exception",
            ),
        )
        assert response.status_code == 201, response.text
        stored = await api.scheduler.get_schedule("tuned")
        listed = (await api.client.get("/api/schedules")).json()["schedules"]
    assert stored.misfire_grace_time == timedelta(seconds=90)
    assert stored.coalesce is CoalescePolicy.all
    assert (listed[0]["misfire_grace_time"], listed[0]["coalesce"]) == (90, "all")


async def test_schedule_settings_left_out_are_passed_explicitly(tmp_path, monkeypatch):
    """A request without the settings still hands each one to APScheduler."""
    seen = {}
    original = AsyncScheduler.add_schedule

    async def add_schedule(self, *args, **kwargs):
        seen.update(kwargs)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(AsyncScheduler, "add_schedule", add_schedule)
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 1})
        )
    assert response.status_code == 201
    assert seen["misfire_grace_time"] is None
    assert seen["coalesce"] is CoalescePolicy.latest
    assert seen["conflict_policy"] is ConflictPolicy.do_nothing


async def test_schedule_same_id_replaced_on_request(tmp_path):
    async with running_api(tmp_path) as api:
        await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 1}, job_id="dup")
        )
        second = await api.client.post(
            "/api/schedule",
            json=schedule(
                {"type": "interval", "hours": 2}, job_id="dup", conflict_policy="replace"
            ),
        )
        stored = await api.scheduler.get_schedules()
    assert second.status_code == 201
    assert [(s.id, s.trigger.hours) for s in stored] == [("dup", 2)]


async def test_schedule_same_id_refused_on_request_is_409(tmp_path):
    async with running_api(tmp_path) as api:
        await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 1}, job_id="dup")
        )
        second = await api.client.post(
            "/api/schedule",
            json=schedule(
                {"type": "interval", "hours": 2}, job_id="dup", conflict_policy="exception"
            ),
        )
        stored = await api.scheduler.get_schedules()
    assert second.status_code == 409
    assert second.json() == {"detail": "Schedule 'dup' already exists."}
    assert [(s.id, s.trigger.hours) for s in stored] == [("dup", 1)]


@pytest.mark.parametrize(
    "field, value",
    [
        ("misfire_grace_time", 0),
        ("misfire_grace_time", -1),
        ("coalesce", "sometimes"),
        ("conflict_policy", "merge"),
    ],
)
async def test_schedule_bad_setting_is_422(tmp_path, field, value):
    async with running_api(tmp_path) as api:
        response = await api.client.post(
            "/api/schedule",
            json=schedule({"type": "interval", "hours": 1}, **{field: value}),
        )
        assert await api.scheduler.get_schedules() == []
    assert response.status_code == 422
    assert error_locations(response) == [("body", field)]


# --- Pausing, resuming and running a schedule ----------------------------------

async def add_hourly(api, schedule_id="hourly", **overrides):
    """An hourly schedule whose first run is an hour away, so none comes during a test."""
    first = datetime.now(timezone.utc) + timedelta(hours=1)
    response = await api.client.post(
        "/api/schedule",
        json=schedule(
            {"type": "interval", "hours": 1, "start_time": first.isoformat()},
            job_id=schedule_id,
            **overrides,
        ),
    )
    assert response.status_code == 201, response.text


async def test_pause_then_resume(tmp_path):
    async with running_api(tmp_path) as api:
        await add_hourly(api)
        paused = await api.client.post("/api/schedules/hourly/pause")
        stored_paused = await api.scheduler.get_schedule("hourly")
        listed = (await api.client.get("/api/schedules")).json()["schedules"]
        resumed = await api.client.post("/api/schedules/hourly/resume")
        stored_resumed = await api.scheduler.get_schedule("hourly")

    assert paused.status_code == 200
    assert paused.json()["id"] == "hourly"
    assert paused.json()["paused"] is True
    assert stored_paused.paused is True
    assert listed[0]["paused"] is True

    assert resumed.status_code == 200
    assert resumed.json()["paused"] is False
    assert stored_resumed.paused is False
    assert datetime.fromisoformat(resumed.json()["next_fire_time"]) == stored_resumed.next_fire_time


async def test_pause_twice_and_resume_unpaused_change_nothing(tmp_path):
    async with running_api(tmp_path) as api:
        await add_hourly(api)
        resumed = await api.client.post("/api/schedules/hourly/resume")
        await api.client.post("/api/schedules/hourly/pause")
        again = await api.client.post("/api/schedules/hourly/pause")
    assert (resumed.status_code, resumed.json()["paused"]) == (200, False)
    assert (again.status_code, again.json()["paused"]) == (200, True)


async def test_resume_skips_run_times_missed_while_paused(tmp_path):
    """Resuming starts from now: a run time that passed while paused is not run late."""
    async with running_api(tmp_path) as api:
        start = datetime.now(timezone.utc) - timedelta(hours=3, minutes=30)
        await api.client.post(
            "/api/schedule",
            json=schedule(
                {"type": "interval", "hours": 1, "start_time": start.isoformat()},
                job_id="behind",
            ),
        )
        await api.client.post("/api/schedules/behind/pause")
        resumed = await api.client.post("/api/schedules/behind/resume")
    next_fire = datetime.fromisoformat(resumed.json()["next_fire_time"])
    assert next_fire >= datetime.now(timezone.utc) - timedelta(seconds=5)
    assert next_fire <= datetime.now(timezone.utc) + timedelta(hours=1)


@pytest.mark.parametrize("action", ["pause", "resume", "run"])
async def test_action_on_unknown_schedule_is_404(tmp_path, action):
    async with running_api(tmp_path) as api:
        response = await api.client.post(f"/api/schedules/never-was/{action}")
        jobs = await api.scheduler.get_jobs()
    assert response.status_code == 404
    assert response.json() == {"detail": "Schedule 'never-was' not found"}
    assert jobs == []


async def wait_for_finished_runs(api, count):
    async with asyncio.timeout(10):
        while True:
            records = api.execution_log.get_recent()
            finished = [r for r in records if r["status"] != "running"]
            if len(finished) >= count:
                return finished
            await asyncio.sleep(0.05)


async def test_run_now_queues_a_scheduler_job_that_runs(tmp_path):
    async with running_api(tmp_path) as api:
        await add_hourly(api, job_params={"n": 5})
        # Not started yet: the job waits in the store, so it can be looked at.
        response = await api.client.post("/api/schedules/hourly/run")
        (queued,) = await api.scheduler.get_jobs()

        await api.scheduler.start_in_background()
        (record,) = await wait_for_finished_runs(api, 1)
        history = await api.client.get("/api/executions", params={"job_id": "hourly"})
        stored = await api.scheduler.get_schedule("hourly")

    assert response.status_code == 202
    assert response.json() == {
        "status": "queued",
        "schedule_id": "hourly",
        "job_id": str(queued.id),
    }
    assert queued.task_id == JOB_EXECUTOR_TASK_ID
    assert list(queued.args) == ["alpha", "echo", {"n": 5}, "hourly"]
    assert queued.metadata == {"manual_run_of": "hourly"}

    # The run is in the history under the schedule's id, like a scheduled
    # one, and carries the scheduler's job id as its run id.
    assert record["status"] == "success"
    assert history.json()["count"] == 1
    assert history.json()["records"][0]["run_id"] == str(queued.id)
    assert history.json()["records"][0]["result"] == {
        "success": True, "method": "echo", "params": {"n": 5},
    }
    # The schedule's own timing is untouched by a run by hand.
    assert stored.last_fire_time is None


async def test_run_now_runs_a_paused_schedule_and_leaves_it_paused(tmp_path):
    async with running_api(tmp_path) as api:
        await add_hourly(api)
        await api.client.post("/api/schedules/hourly/pause")
        await api.scheduler.start_in_background()
        response = await api.client.post("/api/schedules/hourly/run")
        (record,) = await wait_for_finished_runs(api, 1)
        stored = await api.scheduler.get_schedule("hourly")
    assert response.status_code == 202
    assert (record["job_id"], record["status"]) == ("hourly", "success")
    assert stored.paused is True


async def test_a_paused_schedule_produces_no_run(tmp_path):
    """Two schedules fire every 0.2 s; the paused one runs nothing until resumed."""
    async with running_api(tmp_path) as api:
        for schedule_id in ("running", "held"):
            await api.client.post(
                "/api/schedule",
                json=schedule(
                    {"type": "interval", "seconds": 0.2}, job_id=schedule_id
                ),
            )
        paused = await api.client.post("/api/schedules/held/pause")
        assert paused.status_code == 200

        await api.scheduler.start_in_background()
        await wait_for_finished_runs(api, 3)
        await asyncio.sleep(0.5)
        while_paused = {r["job_id"] for r in api.execution_log.get_recent()}
        held_while_paused = await api.scheduler.get_schedule("held")

        await api.client.post("/api/schedules/held/resume")
        async with asyncio.timeout(10):
            while not any(
                r["job_id"] == "held" for r in api.execution_log.get_recent()
            ):
                await asyncio.sleep(0.05)

    assert while_paused == {"running"}
    assert held_while_paused.last_fire_time is None


# --- Removing a schedule --------------------------------------------------------

async def test_remove_schedule(tmp_path):
    async with running_api(tmp_path) as api:
        await api.client.post(
            "/api/schedule", json=schedule({"type": "interval", "hours": 1}, job_id="gone")
        )
        response = await api.client.delete("/api/schedules/gone")
        remaining = await api.client.get("/api/schedules")
    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "message": "Schedule 'gone' removed",
        "schedule_id": "gone",
    }
    assert remaining.json() == {"schedules": [], "count": 0}


async def test_remove_unknown_schedule_is_404(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.delete("/api/schedules/never-was")
    assert response.status_code == 404
    assert response.json() == {"detail": "Schedule 'never-was' not found"}


# --- Running a job now ----------------------------------------------------------

async def test_run_now_answers_with_the_handlers_result(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/run_now", json=job(job_params={"n": 7}))
        history = await api.client.get("/api/executions")
    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "result": {"success": True, "method": "echo", "params": {"n": 7}},
        "message": "Job executed on handler 'alpha'",
    }
    (record,) = history.json()["records"]
    assert record["status"] == "success"
    assert record["job_id"].startswith("immediate_alpha_echo_")
    assert record["result"] == response.json()["result"]


async def test_run_now_failure_is_500_and_is_logged_as_an_error(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/run_now", json=job(job_method="fail"))
        errors = await api.client.get("/api/executions/errors")
    assert response.status_code == 500
    assert response.json() == {
        "detail": "Failed to execute job: Handler returned error: boom"
    }
    assert errors.json()["count"] == 1
    assert errors.json()["errors"][0]["error"] == "Handler returned error: boom"


async def test_run_now_unknown_handler_is_404(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/run_now", json=job(handler_id="nobody"))
        assert api.execution_log.get_recent() == []
    assert response.status_code == 404
    assert response.json() == {"detail": "Handler 'nobody' not registered."}


async def test_run_now_unknown_method_is_400(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/run_now", json=job(job_method="nope"))
    assert response.status_code == 400
    assert response.json() == {
        "detail": "Method 'nope' not exposed by handler 'alpha'."
    }


async def test_run_now_missing_field_is_422(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.post("/api/run_now", json={"handler_id": "alpha"})
    assert response.status_code == 422
    assert error_locations(response) == [("body", "job_method"), ("body", "job_params")]


# --- The execution log ----------------------------------------------------------

EXECUTION_RECORD_FIELDS = {
    "job_id", "handler_id", "method_name", "started_at", "completed_at",
    "duration_ms", "status", "result", "error", "attempt_number", "max_attempts",
    "params_summary", "run_id", "result_summary", "handler_started_at",
    "handler_ended_at", "reported_late",
}


async def run_three_jobs(api):
    """Two successes and one failure, oldest first."""
    await api.client.post("/api/run_now", json=job(job_params={"n": 1}))
    await api.client.post("/api/run_now", json=job(job_method="fail"))
    await api.client.post("/api/run_now", json=job(job_params={"n": 3}))


async def test_executions_newest_first_with_every_field(tmp_path):
    async with running_api(tmp_path) as api:
        await run_three_jobs(api)
        response = await api.client.get("/api/executions")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"count", "limit", "records"}
    assert (body["count"], body["limit"]) == (3, 100)
    assert [record["status"] for record in body["records"]] == ["success", "error", "success"]
    assert body["records"][0]["params_summary"] == "n=3"
    for record in body["records"]:
        assert set(record) == EXECUTION_RECORD_FIELDS
        assert record["handler_id"] == "alpha"
        assert record["max_attempts"] == 1
        started = datetime.fromisoformat(record["started_at"])
        completed = datetime.fromisoformat(record["completed_at"])
        assert started.utcoffset() == timedelta(0)
        assert completed >= started
        assert record["duration_ms"] >= 0


async def test_executions_filters(tmp_path):
    async with running_api(tmp_path) as api:
        await run_three_jobs(api)
        every = (await api.client.get("/api/executions")).json()["records"]
        limited = await api.client.get("/api/executions", params={"limit": 2})
        by_handler = await api.client.get("/api/executions", params={"handler_id": "alpha"})
        by_other = await api.client.get("/api/executions", params={"handler_id": "beta"})
        by_job = await api.client.get(
            "/api/executions", params={"job_id": every[1]["job_id"]}
        )
        by_status = await api.client.get("/api/executions", params={"status": "error"})
        capped = await api.client.get("/api/executions", params={"limit": 5000})

    assert (limited.json()["count"], limited.json()["limit"]) == (2, 2)
    assert limited.json()["records"] == every[:2]
    assert by_handler.json()["count"] == 3
    assert by_other.json() == {"count": 0, "limit": 100, "records": []}
    assert by_job.json()["records"] == [every[1]]
    assert by_status.json()["records"] == [every[1]]
    assert (capped.json()["count"], capped.json()["limit"]) == (3, 1000)


@pytest.mark.parametrize(
    "path, params, location",
    [
        ("/api/executions", {"limit": "many"}, ("query", "limit")),
        ("/api/executions", {"limit": -1}, ("query", "limit")),
        ("/api/executions", {"status": "exploded"}, ("query", "status")),
        ("/api/executions/errors", {"limit": "many"}, ("query", "limit")),
    ],
)
async def test_executions_bad_query_is_422(tmp_path, path, params, location):
    async with running_api(tmp_path) as api:
        response = await api.client.get(path, params=params)
    assert response.status_code == 422
    assert error_locations(response) == [location]


async def test_execution_errors(tmp_path):
    async with running_api(tmp_path) as api:
        await run_three_jobs(api)
        response = await api.client.get("/api/executions/errors")
        capped = await api.client.get("/api/executions/errors", params={"limit": 5000})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"count", "limit", "errors"}
    assert (body["count"], body["limit"]) == (1, 50)
    (error,) = body["errors"]
    assert set(error) == EXECUTION_RECORD_FIELDS
    assert (error["status"], error["method_name"]) == ("error", "fail")
    assert capped.json()["limit"] == 500


async def test_execution_stats_of_an_empty_log(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.get("/api/executions/stats")
    assert response.status_code == 200
    assert response.json() == {
        "total_executions": 0,
        "success_count": 0,
        "error_count": 0,
        "success_rate": 0.0,
        "avg_duration_ms": 0.0,
    }


async def test_execution_stats(tmp_path):
    async with running_api(tmp_path) as api:
        await run_three_jobs(api)
        response = await api.client.get("/api/executions/stats")
    assert response.status_code == 200
    stats = response.json()
    assert set(stats) == {
        "total_executions", "lifetime_executions", "success_count", "error_count",
        "abandoned_count", "success_rate", "avg_duration_ms", "by_handler",
        "buffer_size", "buffer_utilization",
    }
    assert stats["total_executions"] == 3
    assert stats["lifetime_executions"] == 3
    assert (stats["success_count"], stats["error_count"]) == (2, 1)
    assert stats["success_rate"] == pytest.approx(200 / 3)
    assert stats["by_handler"] == {"alpha": {"total": 3, "success": 2, "error": 1}}
    assert stats["buffer_size"] == 50
    assert stats["buffer_utilization"] == pytest.approx(6.0)


async def test_clear_executions(tmp_path):
    async with running_api(tmp_path) as api:
        await run_three_jobs(api)
        response = await api.client.post("/api/executions/clear")
        history = await api.client.get("/api/executions")
        stats = await api.client.get("/api/executions/stats")
    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "message": "Execution history cleared",
    }
    assert history.json() == {"count": 0, "limit": 100, "records": []}
    assert stats.json()["total_executions"] == 0


# --- A scheduled job, end to end -------------------------------------------------

async def test_a_scheduled_job_runs_and_is_logged(tmp_path):
    """The schedule the API stores is one the scheduler can run: it reaches
    the handler through the executor and lands in the execution log."""
    async with running_api(tmp_path) as api:
        await api.scheduler.start_in_background()
        response = await api.client.post(
            "/api/schedule",
            json=schedule(
                {
                    "type": "date",
                    "run_date": (datetime.now(timezone.utc) + timedelta(seconds=0.2)).isoformat(),
                },
                job_id="soon",
                job_params={"n": 42},
            ),
        )
        assert response.status_code == 201

        async with asyncio.timeout(10):
            while not (records := api.execution_log.get_recent()):
                await asyncio.sleep(0.05)
            while records[0]["status"] == "running":
                await asyncio.sleep(0.05)
                records = api.execution_log.get_recent()

        history = await api.client.get("/api/executions", params={"job_id": "soon"})

    (record,) = history.json()["records"]
    assert record["status"] == "success"
    assert (record["handler_id"], record["method_name"]) == ("alpha", "echo")
    assert record["result"] == {"success": True, "method": "echo", "params": {"n": 42}}


# --- The OpenAPI document ---------------------------------------------------------

def test_committed_openapi_equals_a_fresh_export():
    assert COMMITTED_OPENAPI.read_text(encoding="utf-8") == render_openapi(), (
        "openapi.json is stale: run `uv run schedulezero openapi-export` "
        "and commit the result"
    )


def test_openapi_describes_every_route_and_the_trigger_union():
    document = json.loads(COMMITTED_OPENAPI.read_text(encoding="utf-8"))
    assert described_routes(document) == ROUTES

    trigger = document["components"]["schemas"]["ScheduleRequest"]["properties"]["trigger"]
    assert trigger["discriminator"]["propertyName"] == "type"
    assert set(trigger["discriminator"]["mapping"]) == {"date", "interval", "cron"}


async def test_openapi_is_served_and_equals_the_committed_document(tmp_path):
    async with running_api(tmp_path) as api:
        response = await api.client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json() == json.loads(COMMITTED_OPENAPI.read_text(encoding="utf-8"))


def test_openapi_export_command_writes_the_document(tmp_path, monkeypatch):
    output = tmp_path / "out" / "openapi.json"
    output.parent.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["schedulezero", "openapi-export", "--output", str(output)]
    )

    cli_governor.main()

    assert output.read_text(encoding="utf-8") == COMMITTED_OPENAPI.read_text(encoding="utf-8")
    # The command is not a governor action: it leaves no deployment directory.
    assert sorted(path.name for path in tmp_path.iterdir()) == ["out"]
