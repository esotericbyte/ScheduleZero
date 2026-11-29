"""
Asynchronous dispatch: acknowledge, then complete.

Everything here runs in the test's own process, on ports the operating
system hands out: the server's ``JobExecutor``, its ``ZMQRegistrationServer``
with the completion receiver, a real APScheduler ``AsyncScheduler`` on its
in-memory store, and real ``ZMQHandlerBase`` handlers. Where a test needs a
handler that misbehaves (one that predates the protocol, one that takes a job
and is never heard from again, one that never answers), a ``StandInHandler``
plays it on a raw socket.

One test, at the end, goes through ``python -m schedule_zero.server`` and a
handler process, to check that the server is wired the way these parts are.
"""
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import zmq
from apscheduler import AsyncScheduler, JobOutcome, JobReleased
from apscheduler.triggers.date import DateTrigger

from schedule_zero.dispatch_settings import DispatchSettings
from schedule_zero.handler_registry import RegistryManager
from schedule_zero.job_execution_log import JobExecutionLog
from schedule_zero.job_executor import (
    DeliveryError,
    HandlerError,
    JobAbandoned,
    JobExecutor,
)
from schedule_zero.local_job_executor import LoopSafeJobExecutor
from schedule_zero.zmq_client import ZMQClient
from schedule_zero.zmq_registration_server import ZMQRegistrationServer

sys.path.insert(0, str(Path(__file__).parent))
from async_dispatch_handler import TimedHandler  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDLER_SCRIPT = Path(__file__).parent / "async_dispatch_handler.py"
TASK_ID = "job_executor"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def free_tcp_address() -> str:
    return f"tcp://127.0.0.1:{free_port()}"


class StandInHandler:
    """A handler played on a raw socket, for behaviour a real one does not have.

    ``answer`` is called with each request and returns the reply, or None to
    send nothing. The socket is a ROUTER, which a REQ client cannot tell from
    a REP and which may leave a request unanswered.
    """

    def __init__(self, answer):
        self.address = free_tcp_address()
        self.requests = []
        self._answer = answer
        self._stop = threading.Event()
        self._context = zmq.Context()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self):
        router = self._context.socket(zmq.ROUTER)
        router.setsockopt(zmq.RCVTIMEO, 50)
        router.setsockopt(zmq.LINGER, 0)
        router.bind(self.address)
        try:
            while not self._stop.is_set():
                try:
                    identity, empty, payload = router.recv_multipart()
                except zmq.Again:
                    continue
                request = json.loads(payload)
                self.requests.append(request)
                reply = self._answer(request)
                if reply is not None:
                    router.send_multipart([identity, empty, json.dumps(reply).encode()])
        finally:
            router.close()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_exc):
        self._stop.set()
        self._thread.join(timeout=5)
        self._context.term()


class Dispatch:
    """A server's dispatching parts, and the handlers a test starts against them."""

    def __init__(self, tmp_path, settings):
        self.registry = RegistryManager(registry_path=str(tmp_path / "handler_registry.yaml"))
        self.log = JobExecutionLog(max_size=200)
        self.executor = JobExecutor(
            self.registry, execution_log=self.log, settings=settings, base_delay=0.05
        )
        self.server_address = free_tcp_address()
        self.registration_server = ZMQRegistrationServer(
            address=self.server_address,
            registry=self.registry.registry,
            registry_lock=self.registry.lock,
            registry_path=self.registry.registry_path,
            save_registry_callback=self.registry.save,
            completion_receiver=self.executor.receive_completion,
        )
        self._handlers = []

    async def start_handler(self, handler_id="worker", **options) -> TimedHandler:
        """Start a real handler and wait until the server has registered it."""
        handler = TimedHandler(
            handler_id=handler_id,
            handler_address=free_tcp_address(),
            server_address=self.server_address,
            registration_retry_interval=1,
            **options,
        )
        self._handlers.append(handler)
        await asyncio.to_thread(handler.start)
        async with asyncio.timeout(15):
            while not handler.is_registered:
                await asyncio.sleep(0.02)
        return handler

    def register_stand_in(self, handler_id, stand_in, protocol=None):
        """Put a stand-in handler in the registry, as its registration would."""
        entry = {"address": stand_in.address, "methods": ["work"], "client": None}
        if protocol is not None:
            entry["protocol"] = protocol
        self.registry.registry[handler_id] = entry

    def report(self, **params) -> dict:
        """Send a completion report to the registration socket. Blocking."""
        with ZMQClient(self.server_address, timeout=5000) as client:
            return client.call("report_completion", params)

    def record_of(self, job_id) -> dict:
        (record,) = self.log.get_by_job(job_id)
        return record

    async def stop(self):
        for handler in self._handlers:
            await asyncio.to_thread(handler.stop)
        await self.registration_server.stop()
        self.executor.close()


@asynccontextmanager
async def dispatching(tmp_path, **settings):
    """The dispatching parts of a server, for the length of one test."""
    dispatch = Dispatch(tmp_path, DispatchSettings(**settings))
    dispatch.registration_server.start(asyncio.get_running_loop())
    async with asyncio.timeout(5):
        while not dispatch.registration_server.running:
            await asyncio.sleep(0.01)
    try:
        yield dispatch
    finally:
        await dispatch.stop()


@asynccontextmanager
async def scheduling(executor, max_running_jobs):
    """A scheduler that runs ``executor`` as the server's one task."""
    released: dict[str, JobReleased] = {}

    def on_released(event: JobReleased) -> None:
        released[str(event.schedule_id)] = event

    async with AsyncScheduler() as scheduler:
        scheduler.subscribe(on_released, JobReleased)
        await scheduler.configure_task(TASK_ID, func=executor, max_running_jobs=max_running_jobs)
        await scheduler.start_in_background()
        yield scheduler, released


async def schedule_job(scheduler, job_id, handler_id, method, params, *, due_in):
    await scheduler.add_schedule(
        TASK_ID,
        DateTrigger(datetime.now(timezone.utc) + timedelta(seconds=due_in)),
        args=[handler_id, method, params, job_id],
        id=job_id,
    )


async def until_released(released, *job_ids, within=20):
    async with asyncio.timeout(within):
        while not all(job_id in released for job_id in job_ids):
            await asyncio.sleep(0.02)


def span_of(handler, tag):
    """The (start, end) of the handler's ``work`` call tagged ``tag``."""
    (call,) = [call for call in handler._calls_of("work") if call[1].get("tag") == tag]
    return call[2], call[3]


# --- Two long jobs overlap -------------------------------------------------------

async def test_two_long_jobs_on_two_handlers_overlap(tmp_path):
    """Both handlers are as they come: one job at a time each."""
    async with dispatching(tmp_path) as dispatch:
        one, two = await dispatch.start_handler("one"), await dispatch.start_handler("two")
        async with scheduling(dispatch.executor, max_running_jobs=8) as (scheduler, released):
            await schedule_job(scheduler, "first", "one", "work", {"seconds": 0.8, "tag": "a"}, due_in=0.2)
            await schedule_job(scheduler, "second", "two", "work", {"seconds": 0.8, "tag": "b"}, due_in=0.2)
            await until_released(released, "first", "second")

        assert all(event.outcome is JobOutcome.success for event in released.values())
        (a_start, a_end), (b_start, b_end) = span_of(one, "a"), span_of(two, "b")
        # Each was still running when the other started.
        assert a_start < b_end and b_start < a_end
        assert min(a_end, b_end) - max(a_start, b_start) > 0.5


async def test_two_long_jobs_on_one_handler_overlap_when_it_has_the_workers(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler(max_workers=2)
        async with scheduling(dispatch.executor, max_running_jobs=8) as (scheduler, released):
            await schedule_job(scheduler, "first", "worker", "work", {"seconds": 0.8, "tag": "a"}, due_in=0.2)
            await schedule_job(scheduler, "second", "worker", "work", {"seconds": 0.8, "tag": "b"}, due_in=0.2)
            await until_released(released, "first", "second")

        assert all(event.outcome is JobOutcome.success for event in released.values())
        (a_start, a_end), (b_start, b_end) = span_of(handler, "a"), span_of(handler, "b")
        assert min(a_end, b_end) - max(a_start, b_start) > 0.5
        # Each ran on a worker thread of its own.
        assert len({call[4] for call in handler._calls_of("work")}) == 2


async def test_with_one_running_job_allowed_the_same_two_jobs_queue(tmp_path):
    """APScheduler's own default, 1, is what the server's setting replaces."""
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler(max_workers=2)
        async with scheduling(dispatch.executor, max_running_jobs=1) as (scheduler, released):
            await schedule_job(scheduler, "first", "worker", "work", {"seconds": 0.4, "tag": "a"}, due_in=0.2)
            await schedule_job(scheduler, "second", "worker", "work", {"seconds": 0.4, "tag": "b"}, due_in=0.2)
            await until_released(released, "first", "second")

        (a_start, a_end), (b_start, b_end) = span_of(handler, "a"), span_of(handler, "b")
        assert a_end <= b_start or b_end <= a_start


async def test_a_handler_runs_one_job_at_a_time_unless_it_asks_for_more(tmp_path):
    """Both jobs are taken on at once, so neither fails to be delivered
    while the other runs, which is what happened before."""
    async with dispatching(tmp_path, delivery_timeout=0.3) as dispatch:
        handler = await dispatch.start_handler()
        assert handler.max_workers == 1
        results = await asyncio.gather(
            dispatch.executor("worker", "work", {"seconds": 0.6, "tag": "a"}, "first"),
            dispatch.executor("worker", "work", {"seconds": 0.6, "tag": "b"}, "second"),
        )

        assert [result["tag"] for result in results] == ["a", "b"]
        (a_start, a_end), (b_start, b_end) = span_of(handler, "a"), span_of(handler, "b")
        assert a_end <= b_start or b_end <= a_start
        assert len(handler._calls_of("work")) == 2
        assert [dispatch.record_of(job)["attempt_number"] for job in ("first", "second")] == [1, 1]


async def test_the_job_stays_open_until_the_handler_has_finished(tmp_path):
    """JobReleased comes after the work ended, not at the acknowledgement."""
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler()
        released_at = {}
        async with scheduling(dispatch.executor, max_running_jobs=8) as (scheduler, released):
            scheduler.subscribe(
                lambda event: released_at.setdefault(str(event.schedule_id), time.monotonic()),
                JobReleased,
            )
            await schedule_job(scheduler, "long", "worker", "work", {"seconds": 0.6, "tag": "a"}, due_in=0.1)
            await until_released(released, "long")

        _start, end = span_of(handler, "a")
        assert released_at["long"] >= end
        assert released["long"].outcome is JobOutcome.success
        record = dispatch.record_of("long")
        # A scheduled run is identified by APScheduler's own job id.
        assert record["run_id"] == str(released["long"].job_id)


# --- A job longer than the delivery timeout ---------------------------------------

async def test_a_job_longer_than_the_delivery_timeout_completes_once(tmp_path):
    async with dispatching(tmp_path, delivery_timeout=0.3) as dispatch:
        handler = await dispatch.start_handler()
        result = await dispatch.executor("worker", "work", {"seconds": 1.2, "tag": "long"}, "long-job")

        assert result == {"worked": 1.2, "tag": "long", "success": True}
        # Three delivery timeouts passed while it ran, and it was sent once.
        assert len(handler._calls_of("work")) == 1
        record = dispatch.record_of("long-job")
        assert (record["status"], record["attempt_number"]) == ("success", 1)
        assert record["duration_ms"] >= 1200
        assert record["result"] == result
        assert record["result_summary"] == '{"success": true, "tag": "long", "worked": 1.2}'
        assert record["error"] is None and record["reported_late"] is False
        # The handler's own times are in the record, inside the server's.
        started, ended = (
            datetime.fromisoformat(record[name]) for name in ("handler_started_at", "handler_ended_at")
        )
        assert (ended - started).total_seconds() >= 1.2
        assert datetime.fromisoformat(record["started_at"]) <= started
        assert ended <= datetime.fromisoformat(record["completed_at"])


@pytest.mark.slow
async def test_a_job_longer_than_the_old_ten_second_timeout_completes_once(tmp_path):
    """The same, on the default settings: 10 s to deliver, and an 11 s job."""
    async with dispatching(tmp_path) as dispatch:
        assert dispatch.executor.settings.delivery_timeout == 10
        handler = await dispatch.start_handler()
        result = await dispatch.executor("worker", "work", {"seconds": 11, "tag": "long"}, "long-job")

        assert result["success"] is True
        assert len(handler._calls_of("work")) == 1
        record = dispatch.record_of("long-job")
        assert (record["status"], record["attempt_number"]) == ("success", 1)
        assert record["duration_ms"] >= 11000


async def test_a_handler_that_answers_with_the_result_is_still_accepted(tmp_path):
    """A handler from before the protocol: no acknowledgement, no report."""
    def old_handler(request):
        return {"success": True, "did": request["method"], "with": request["params"]}

    async with dispatching(tmp_path) as dispatch:
        with StandInHandler(old_handler) as stand_in:
            dispatch.register_stand_in("old", stand_in)
            result = await dispatch.executor("old", "work", {"n": 1}, "old-job")

        assert result == {"success": True, "did": "work", "with": {"n": 1}}
        record = dispatch.record_of("old-job")
        assert (record["status"], record["result"]) == ("success", result)
        assert record["handler_started_at"] is None


async def test_a_slow_handler_that_answers_with_the_result_is_not_sent_the_job_again(tmp_path):
    """Before, its job was sent three times, once for each timeout."""
    def slow_old_handler(request):
        time.sleep(1.0)
        return {"success": True}

    async with dispatching(tmp_path, delivery_timeout=0.3) as dispatch:
        with StandInHandler(slow_old_handler) as stand_in:
            dispatch.register_stand_in("old", stand_in)
            result = await dispatch.executor("old", "work", {}, "old-job")
            await asyncio.sleep(0.5)

            assert result == {"success": True}
            assert len(stand_in.requests) == 1
        assert dispatch.record_of("old-job")["attempt_number"] == 1


async def test_a_handlers_error_fails_the_job_and_is_not_retried(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler()
        with pytest.raises(HandlerError, match="Handler returned error: the job went wrong"):
            await dispatch.executor("worker", "fail", {}, "bad-job")

        assert len(handler._calls_of("fail")) == 1
        record = dispatch.record_of("bad-job")
        assert (record["status"], record["attempt_number"]) == ("error", 1)
        assert record["error"] == "Handler returned error: the job went wrong"


# --- A synchronous handler does not delay another job ------------------------------

async def test_a_synchronous_handler_does_not_delay_another_job_due_meanwhile(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler(max_workers=2)
        released_at = {}
        lateness = []

        async def watch_the_loop():
            while True:
                asked = time.monotonic()
                await asyncio.sleep(0.01)
                lateness.append(time.monotonic() - asked - 0.01)

        watcher = asyncio.create_task(watch_the_loop())
        try:
            async with scheduling(dispatch.executor, max_running_jobs=8) as (scheduler, released):
                scheduler.subscribe(
                    lambda event: released_at.setdefault(str(event.schedule_id), time.monotonic()),
                    JobReleased,
                )
                await schedule_job(scheduler, "blocking", "worker", "work", {"seconds": 1.5, "tag": "long"}, due_in=0.2)
                await schedule_job(scheduler, "quick", "worker", "echo", {"n": 1}, due_in=0.6)
                await until_released(released, "blocking", "quick")
        finally:
            watcher.cancel()

        long_start, long_end = span_of(handler, "long")
        (echo,) = handler._calls_of("echo")
        # The quick job fell due while the blocking one ran, started on time,
        # and was finished and released before the blocking one ended.
        assert long_start < echo[2] < long_end
        quick = released["quick"]
        assert quick.started_at - quick.scheduled_start < timedelta(seconds=0.3)
        assert released_at["quick"] < long_end
        assert released["blocking"].outcome is JobOutcome.success
        # The blocking job ran in a handler's worker thread, and the event
        # loop was never held: time.sleep(1.5) on it would show here.
        assert max(lateness) < 0.5


def blocking_local_job(marks):
    marks["blocking_thread"] = threading.current_thread().name
    time.sleep(0.8)


async def quick_local_job(marks):
    marks["quick_thread"] = threading.current_thread().name


async def test_a_synchronous_callable_scheduled_directly_runs_off_the_event_loop():
    """The server's scheduler executor, for a function scheduled without a handler."""
    marks = {}
    released: dict[str, JobReleased] = {}
    async with AsyncScheduler(job_executors={"default": LoopSafeJobExecutor()}) as scheduler:
        scheduler.subscribe(lambda event: released.__setitem__(str(event.schedule_id), event), JobReleased)
        now = datetime.now(timezone.utc)
        await scheduler.add_schedule(
            blocking_local_job, DateTrigger(now + timedelta(seconds=0.2)), args=[marks], id="blocking"
        )
        await scheduler.add_schedule(
            quick_local_job, DateTrigger(now + timedelta(seconds=0.5)), args=[marks], id="quick"
        )
        await scheduler.start_in_background()
        await until_released(released, "blocking", "quick")

    assert all(event.outcome is JobOutcome.success for event in released.values())
    loop_thread = threading.current_thread().name
    assert marks["blocking_thread"] != loop_thread
    assert marks["quick_thread"] == loop_thread
    quick = released["quick"]
    # Due 0.3 s into a 0.8 s block: on the loop it would start 0.5 s late.
    assert quick.started_at - quick.scheduled_start < timedelta(seconds=0.25)


# --- A completion for an unknown run -----------------------------------------------

async def test_a_completion_for_an_unknown_run_is_refused(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        answer = await asyncio.to_thread(
            dispatch.report,
            run_id="never-dispatched",
            handler_id="worker",
            outcome="success",
            result={"success": True},
        )
        assert answer["success"] is False
        assert answer["status"] == "unknown_run"
        assert answer["error"] == "Unknown run: never-dispatched"
        assert dispatch.log.get_recent() == []


async def test_a_second_report_and_a_report_from_another_handler_are_refused(tmp_path):
    def takes_the_job(request):
        return {"accepted": True, "run_id": request["run_id"]}

    async with dispatching(tmp_path) as dispatch:
        with StandInHandler(takes_the_job) as stand_in:
            dispatch.register_stand_in("worker", stand_in, protocol=2)
            job = asyncio.create_task(dispatch.executor("worker", "work", {}, "reported"))
            async with asyncio.timeout(5):
                while not stand_in.requests:
                    await asyncio.sleep(0.01)
            run_id = stand_in.requests[0]["run_id"]

            impostor = await asyncio.to_thread(
                dispatch.report, run_id=run_id, handler_id="someone-else", outcome="success"
            )
            assert (impostor["success"], impostor["status"]) == (False, "wrong_handler")
            assert not job.done()

            first = await asyncio.to_thread(
                dispatch.report, run_id=run_id, handler_id="worker", outcome="success", result={"n": 1}
            )
            assert first == {"success": True, "run_id": run_id, "status": "recorded"}
            assert await job == {"n": 1}

            second = await asyncio.to_thread(
                dispatch.report, run_id=run_id, handler_id="worker", outcome="error", error="again"
            )
            assert (second["success"], second["status"]) == (False, "already_completed")
        assert dispatch.record_of("reported")["status"] == "success"


async def test_a_report_that_cannot_be_read_is_refused(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        answer = await asyncio.to_thread(
            dispatch.report, run_id="some-run", handler_id="worker", outcome="finished"
        )
        assert answer["success"] is False
        assert answer["error"].startswith("Invalid completion report: outcome:")


# --- A lost handler -----------------------------------------------------------------

async def test_a_lost_handler_is_recorded_as_abandoned_and_not_sent_the_job_again(tmp_path):
    """It took the job on and was never heard from again."""
    def takes_the_job(request):
        return {"accepted": True, "run_id": request["run_id"]}

    async with dispatching(tmp_path, max_job_duration=0.6) as dispatch:
        with StandInHandler(takes_the_job) as stand_in:
            dispatch.register_stand_in("lost", stand_in, protocol=2)
            started = time.monotonic()
            with pytest.raises(JobAbandoned, match="it may still be running"):
                await dispatch.executor("lost", "work", {}, "lost-job")
            assert 0.6 <= time.monotonic() - started < 2
            await asyncio.sleep(0.3)
            assert len(stand_in.requests) == 1

            record = dispatch.record_of("lost-job")
            assert (record["status"], record["attempt_number"]) == ("abandoned", 1)
            assert "did not report its completion within 0.6 s" in record["error"]
            assert dispatch.log.get_stats()["abandoned_count"] == 1

            # The handler was working after all. Its report is still recorded.
            late = await asyncio.to_thread(
                dispatch.report,
                run_id=record["run_id"],
                handler_id="lost",
                outcome="success",
                result={"success": True},
            )
            assert (late["success"], late["status"]) == (True, "recorded_late")
        record = dispatch.record_of("lost-job")
        assert (record["status"], record["reported_late"]) == ("success", True)


async def test_an_abandoned_scheduled_job_is_released_with_an_error(tmp_path):
    def takes_the_job(request):
        return {"accepted": True, "run_id": request["run_id"]}

    async with dispatching(tmp_path, max_job_duration=0.5) as dispatch:
        with StandInHandler(takes_the_job) as stand_in:
            dispatch.register_stand_in("lost", stand_in, protocol=2)
            async with scheduling(dispatch.executor, max_running_jobs=8) as (scheduler, released):
                await schedule_job(scheduler, "lost-job", "lost", "work", {}, due_in=0.1)
                await until_released(released, "lost-job")

        event = released["lost-job"]
        assert event.outcome is JobOutcome.error
        assert event.exception_type == "schedule_zero.job_executor.JobAbandoned"
        assert dispatch.record_of("lost-job")["status"] == "abandoned"


async def test_the_duration_a_job_may_run_is_set_for_a_handler_and_for_a_method(tmp_path):
    def takes_the_job(request):
        return {"accepted": True, "run_id": request["run_id"]}

    settings = dict(max_job_duration=30, job_durations={"lost": 20, "lost.work": 0.4})
    async with dispatching(tmp_path, **settings) as dispatch:
        assert dispatch.executor.settings.max_duration_for("lost", "work") == 0.4
        assert dispatch.executor.settings.max_duration_for("lost", "other") == 20
        assert dispatch.executor.settings.max_duration_for("worker", "work") == 30
        with StandInHandler(takes_the_job) as stand_in:
            dispatch.register_stand_in("lost", stand_in, protocol=2)
            with pytest.raises(JobAbandoned, match="within 0.4 s"):
                await dispatch.executor("lost", "work", {}, "lost-job")


# --- A request that is not delivered ---------------------------------------------------

async def test_a_handler_that_never_acknowledges_is_tried_again_and_then_fails(tmp_path):
    async with dispatching(tmp_path, delivery_timeout=0.2, delivery_attempts=3) as dispatch:
        with StandInHandler(lambda request: None) as stand_in:
            dispatch.register_stand_in("mute", stand_in, protocol=2)
            with pytest.raises(DeliveryError, match="did not acknowledge within 0.2 s"):
                await dispatch.executor("mute", "work", {}, "mute-job")
            await asyncio.sleep(0.2)

            # Every attempt carried the same run identity.
            assert len(stand_in.requests) == 3
            assert len({request["run_id"] for request in stand_in.requests}) == 1
        record = dispatch.record_of("mute-job")
        assert (record["status"], record["attempt_number"], record["max_attempts"]) == ("error", 3, 3)


async def test_a_handler_that_is_not_listening_gets_the_job_when_it_comes_up(tmp_path):
    async with dispatching(tmp_path, delivery_timeout=0.3, delivery_attempts=5) as dispatch:
        address = free_tcp_address()
        dispatch.registry.registry["late"] = {
            "address": address, "methods": ["work"], "protocol": 2, "client": None
        }
        job = asyncio.create_task(dispatch.executor("late", "work", {"n": 1}, "late-job"))
        await asyncio.sleep(0.5)
        assert dispatch.record_of("late-job")["status"] in ("retry", "running")

        def takes_and_finishes(request):
            threading.Thread(
                target=dispatch.report,
                kwargs=dict(run_id=request["run_id"], handler_id="late", outcome="success", result={"ok": 1}),
            ).start()
            return {"accepted": True, "run_id": request["run_id"]}

        stand_in = StandInHandler(takes_and_finishes)
        stand_in.address = address
        with stand_in:
            assert await job == {"ok": 1}
            assert len(stand_in.requests) == 1
        record = dispatch.record_of("late-job")
        assert record["status"] == "success" and record["attempt_number"] >= 2


async def test_a_handler_that_is_never_there_fails_as_not_delivered(tmp_path):
    async with dispatching(tmp_path, delivery_timeout=0.2, delivery_attempts=2) as dispatch:
        dispatch.registry.registry["gone"] = {
            "address": free_tcp_address(), "methods": ["work"], "protocol": 2, "client": None
        }
        with pytest.raises(DeliveryError, match="did not accept a connection within 0.2 s"):
            await dispatch.executor("gone", "work", {}, "gone-job")
        record = dispatch.record_of("gone-job")
        assert (record["status"], record["attempt_number"]) == ("error", 2)


async def test_a_request_sent_twice_is_run_once(tmp_path):
    """What makes it safe to send an unacknowledged request again."""
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler()
        request = {"method": "echo", "params": {"n": 1}, "run_id": "sent-twice"}

        def send_twice():
            answers = []
            context = zmq.Context()
            for _ in range(2):
                req = context.socket(zmq.REQ)
                req.setsockopt(zmq.RCVTIMEO, 5000)
                req.setsockopt(zmq.LINGER, 0)
                req.connect(handler.handler_address)
                req.send_string(json.dumps(request))
                answers.append(json.loads(req.recv_string()))
                req.close()
            context.term()
            return answers

        first, second = await asyncio.to_thread(send_twice)
        assert first == {"accepted": True, "run_id": "sent-twice"}
        assert second == {"accepted": True, "run_id": "sent-twice", "duplicate": True}
        await asyncio.sleep(0.3)
        assert len(handler._calls_of("echo")) == 1


# --- Stopping a handler -------------------------------------------------------------------

async def test_a_handler_told_to_stop_waits_its_grace_for_a_job_and_no_longer(tmp_path):
    async with dispatching(tmp_path, max_job_duration=1.5) as dispatch:
        handler = await dispatch.start_handler(shutdown_grace=0.3)
        job = asyncio.create_task(dispatch.executor("worker", "work", {"seconds": 4, "tag": "long"}, "cut-short"))
        async with asyncio.timeout(5):
            while not any(thread.name.startswith("worker-job-") for thread in threading.enumerate()):
                await asyncio.sleep(0.02)
        workers = [thread for thread in threading.enumerate() if thread.name.startswith("worker-job-")]
        # Daemon threads: a job still running does not keep the process from exiting.
        assert workers and all(thread.daemon for thread in workers)

        started = time.monotonic()
        await asyncio.to_thread(handler.stop)
        assert 0.3 <= time.monotonic() - started < 3

        # Its completion is never reported, and the server records that.
        with pytest.raises(JobAbandoned):
            await job
        assert dispatch.record_of("cut-short")["status"] == "abandoned"


async def test_a_handler_told_to_stop_lets_a_short_job_finish_and_report(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler(shutdown_grace=5)
        job = asyncio.create_task(dispatch.executor("worker", "work", {"seconds": 0.8, "tag": "short"}, "finishes"))
        await asyncio.sleep(0.3)
        await asyncio.to_thread(handler.stop)

        assert (await job)["tag"] == "short"
        assert dispatch.record_of("finishes")["status"] == "success"


# --- Concurrent calls to one handler ----------------------------------------------------

async def test_concurrent_jobs_to_one_handler_each_get_their_own_result(tmp_path):
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler(max_workers=8)
        results = await asyncio.gather(
            *(dispatch.executor("worker", "echo", {"n": n}, f"job-{n}") for n in range(40))
        )

        assert results == [{"echo": {"n": n}, "success": True} for n in range(40)]
        assert sorted(call[1]["n"] for call in handler._calls_of("echo")) == list(range(40))
        records = dispatch.log.get_recent()
        assert len(records) == 40
        assert all(record["status"] == "success" for record in records)
        assert len({record["run_id"] for record in records}) == 40


async def test_one_blocking_client_shared_by_threads_does_not_corrupt_its_socket(tmp_path):
    """The lock in ZMQClient: without it a REQ socket used by two threads
    fails with a state error or hands one thread another's reply."""
    async with dispatching(tmp_path) as dispatch:
        handler = await dispatch.start_handler()
        client = ZMQClient(handler.handler_address, timeout=5000)
        client.connect()
        failures = []

        def call_many(thread_number):
            for n in range(25):
                sent = {"thread": thread_number, "n": n}
                try:
                    reply = client.call("echo", sent)
                    if reply != {"echo": sent, "success": True}:
                        failures.append(("crossed", sent, reply))
                except Exception as exc:
                    failures.append(("raised", sent, repr(exc)))

        def run_threads():
            threads = [threading.Thread(target=call_many, args=(number,)) for number in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        try:
            await asyncio.to_thread(run_threads)
        finally:
            client.terminate()
        assert failures == []
        assert len(handler._calls_of("echo")) == 200


# --- The settings -------------------------------------------------------------------------

def test_dispatch_settings_default_to_more_than_one_running_job():
    settings = DispatchSettings()
    assert settings.max_running_jobs == 8
    assert (settings.delivery_timeout, settings.delivery_attempts) == (10, 3)
    assert settings.max_job_duration == 3600


def test_dispatch_settings_come_from_the_configuration_and_the_environment_wins():
    config = {
        "dispatch": {
            "max_running_jobs": 4,
            "delivery_timeout": 5,
            "max_job_duration": 120,
            "job_durations": {"reports": 600, "reports.monthly": 7200},
        }
    }
    settings = DispatchSettings.from_config(config, environ={})
    assert (settings.max_running_jobs, settings.delivery_timeout) == (4, 5.0)
    assert settings.max_duration_for("reports", "monthly") == 7200
    assert settings.max_duration_for("reports", "daily") == 600
    assert settings.max_duration_for("other", "daily") == 120

    overridden = DispatchSettings.from_config(
        config, environ={"SCHEDULEZERO_MAX_RUNNING_JOBS": "16", "SCHEDULEZERO_MAX_JOB_DURATION": "30"}
    )
    assert (overridden.max_running_jobs, overridden.max_job_duration) == (16, 30.0)
    assert DispatchSettings.from_config(None, environ={}) == DispatchSettings()


@pytest.mark.parametrize(
    "config, message",
    [
        ({"dispatch": {"max_running_jobs": 0}}, "max_running_jobs must be at least 1"),
        ({"dispatch": {"max_running_jobs": 2.5}}, "dispatch.max_running_jobs must be a number"),
        ({"dispatch": {"delivery_timeout": -1}}, "delivery_timeout must be a positive number"),
        ({"dispatch": {"max_job_duration": "soon"}}, "dispatch.max_job_duration must be a number"),
        ({"dispatch": {"job_durations": {"reports": 0}}}, "job_durations['reports'] must be a positive"),
        ({"dispatch": {"max_runing_jobs": 4}}, "unknown keys in the 'dispatch' section"),
        ({"dispatch": [4]}, "must be a mapping"),
    ],
)
def test_dispatch_settings_that_cannot_be_used_are_refused(config, message):
    with pytest.raises(ValueError) as refused:
        DispatchSettings.from_config(config, environ={})
    assert message in str(refused.value)


# --- Through a real server -------------------------------------------------------------------

def wait_for(condition, within, what):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            value = condition()
        except httpx.HTTPError:
            value = None
        if value:
            return value
        time.sleep(0.1)
    pytest.fail(f"timed out waiting for {what}")


def test_a_real_server_runs_two_long_jobs_at_once_and_records_their_completions(tmp_path):
    """``python -m schedule_zero.server`` and a handler process, on free ports.

    The delivery timeout is set to one second and each job takes three, so
    the jobs complete only if the server waits for the completion report,
    and the two finish inside five seconds only if they overlap.
    """
    http_port, zmq_port = free_port(), free_port()
    base_url = f"http://127.0.0.1:{http_port}"
    env = {
        **os.environ,
        "SCHEDULEZERO_DEPLOYMENT": "default",
        "SCHEDULEZERO_PORT": str(http_port),
        "SCHEDULEZERO_ZMQ_PORT": str(zmq_port),
        "SCHEDULEZERO_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'jobs.db'}",
        "SCHEDULEZERO_REGISTRY_PATH": str(tmp_path / "handler_registry.yaml"),
        "SCHEDULEZERO_CONFIG_PATH": str(tmp_path / "config.yaml"),
        "SCHEDULEZERO_DELIVERY_TIMEOUT": "1",
        "PYTHONPATH": os.pathsep.join(
            filter(None, [str(REPO_ROOT / "src"), os.environ.get("PYTHONPATH", "")])
        ),
    }
    (tmp_path / "config.yaml").write_text("instance_name: dispatch test\n")
    logs = {name: open(tmp_path / f"{name}.log", "w") for name in ("server", "handler")}
    processes = []

    def log_tail(name):
        logs[name].flush()
        return (tmp_path / f"{name}.log").read_text()[-3000:]

    try:
        server = subprocess.Popen(
            [sys.executable, "-m", "schedule_zero.server"],
            cwd=tmp_path, env=env, stdout=logs["server"], stderr=subprocess.STDOUT,
        )
        processes.append(server)
        wait_for(
            lambda: server.poll() is None and httpx.get(f"{base_url}/api/health", timeout=2).status_code == 200,
            within=30, what=f"the server to answer; its log:\n{log_tail('server')}",
        )

        handler = subprocess.Popen(
            [sys.executable, str(HANDLER_SCRIPT), "timed", free_tcp_address(), f"tcp://127.0.0.1:{zmq_port}", "2"],
            cwd=tmp_path, env=env, stdout=logs["handler"], stderr=subprocess.STDOUT,
        )
        processes.append(handler)
        wait_for(
            lambda: any(
                entry["id"] == "timed" and entry["status"] == "Connected"
                for entry in httpx.get(f"{base_url}/api/handlers", timeout=5).json()["handlers"]
            ),
            within=30, what=f"the handler to register; its log:\n{log_tail('handler')}",
        )

        due = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
        for tag in ("a", "b"):
            response = httpx.post(
                f"{base_url}/api/schedule",
                json={
                    "handler_id": "timed",
                    "job_method": "work",
                    "job_params": {"seconds": 3, "tag": tag},
                    "trigger": {"type": "date", "run_date": due},
                    "job_id": f"long-{tag}",
                },
                timeout=5,
            )
            assert response.status_code == 201, response.text

        def both_ended():
            records = httpx.get(f"{base_url}/api/executions", timeout=5).json()["records"]
            ended = [record for record in records if record["status"] != "running"]
            return ended if len(ended) == 2 else None

        records = wait_for(
            both_ended, within=30, what=f"both jobs to end; the server's log:\n{log_tail('server')}"
        )
        assert [record["status"] for record in records] == ["success", "success"], records
        assert all(record["attempt_number"] == 1 for record in records)
        assert all(record["duration_ms"] >= 3000 for record in records)
        spans = [
            (datetime.fromisoformat(record["handler_started_at"]), datetime.fromisoformat(record["handler_ended_at"]))
            for record in records
        ]
        # Each was still running when the other started: they overlapped.
        assert spans[0][0] < spans[1][1] and spans[1][0] < spans[0][1]
        assert sorted(record["result"]["tag"] for record in records) == ["a", "b"]
    finally:
        for process in reversed(processes):
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
        for log in logs.values():
            log.close()
