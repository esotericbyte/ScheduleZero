"""Running one job on a remote handler, without holding anything while it runs.

``JobExecutor`` is the callable every schedule runs. It is a coroutine: it
sends the request, waits for the handler to acknowledge it, and then waits
for the handler's completion report, which arrives on the registration socket
and is matched to this run by its identity. So the scheduler's job stays open
until the handler has finished, and APScheduler's ``JobReleased`` means that
the work ended. No thread waits for a handler, and neither does the event
loop.

Three waits are bounded, each on its own:

1. Delivery. The handler must accept the connection and acknowledge within
   the delivery timeout. A request that was not delivered is sent again, up
   to the configured number of attempts, under the same run identity.
2. The job. Once acknowledged, the job may run for its maximum duration. A
   job that has not completed by then is recorded as abandoned and is not
   sent again, because the handler may still be working on it.
3. Nothing else. A handler's error is the job's error and is not retried.

A handler that does not acknowledge, because it predates the protocol,
answers the request with the result itself. That answer is accepted as the
completion, and it is waited for on the same socket for as long as the job
may run.
"""
import asyncio
import random
from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol
from uuid import uuid4

import zmq.asyncio
from apscheduler import current_job

from .dispatch_protocol import (
    OUTCOME_SUCCESS,
    PROTOCOL_ACKNOWLEDGED,
    PROTOCOL_DIRECT,
    RUN_ID,
    is_acknowledgement,
)
from .dispatch_settings import DispatchSettings
from .logging_config import get_logger
from .run_tracker import CompletionReport, RunTracker, WriteCompletion
from .zmq_client import HandlerExchange

logger = get_logger(__name__, component="JobExecutor")


class DeliveryError(ConnectionError):
    """The request did not reach a handler that took it on."""


class HandlerError(RuntimeError):
    """The handler ran the job and reported that it failed."""


class JobAbandoned(TimeoutError):
    """The server stopped waiting for a job its handler may still be running."""


class Exchange(Protocol):
    """One request to a handler and the replies to it."""

    async def send(self, message: dict) -> None: ...

    async def receive(self) -> Any: ...

    def close(self) -> None: ...


class JobExecutor:
    """Runs jobs on remote handlers: acknowledge, then complete."""

    def __init__(
        self,
        registry_manager,
        execution_log=None,
        max_retries: int | None = None,
        base_delay: float = 1.0,
        *,
        settings: DispatchSettings | None = None,
        connect: Callable[[str], Exchange] | None = None,
        write_completion: WriteCompletion | None = None,
        receives_completions: bool = True,
    ):
        """
        Initialize the job executor.

        Args:
            registry_manager: RegistryManager instance for accessing handlers
            execution_log: JobExecutionLog instance for tracking executions
            max_retries: How many times a request that was not delivered is
                sent (default: the settings' ``delivery_attempts``)
            base_delay: Base delay in seconds for exponential backoff between
                delivery attempts (default: 1.0)
            settings: The delivery timeout and the durations jobs may run for
            connect: Opens an exchange with the handler at an address. The
                default opens a ZeroMQ socket for each request.
            write_completion: Where a completion is written, in place of the
                execution log's ``record_completion``
            receives_completions: Whether ``receive_completion`` is served to
                handlers, on a registration socket. Where it is not, pass
                False: requests then carry no run identity, and every handler
                answers with the result.
        """
        self.registry_manager = registry_manager
        self.execution_log = execution_log
        self.settings = settings if settings is not None else DispatchSettings()
        self.max_retries = self.settings.delivery_attempts if max_retries is None else max_retries
        self.base_delay = base_delay
        self.receives_completions = receives_completions
        self.backoff_factor = 2.0
        self.jitter_factor = 0.5

        if write_completion is None and execution_log is not None:
            write_completion = execution_log.record_completion
        self.runs = RunTracker(write_completion)

        self._connect = connect if connect is not None else self._open_zmq_exchange
        self._zmq_context: zmq.asyncio.Context | None = None

    def receive_completion(self, params: Any) -> dict:
        """Answer a handler's completion report. This is the registration socket's receiver."""
        return self.runs.receive(params)

    async def __call__(self, handler_id: str, method_name: str, job_params: dict, job_id: str = "unknown"):
        """
        Run a job on a remote handler and return when the handler has finished.

        This method is called by APScheduler when a job is triggered.

        Args:
            handler_id: The unique identifier of the handler
            method_name: The name of the method to call on the handler
            job_params: Dictionary of parameters to pass to the method
            job_id: The schedule's id, for tracking

        Returns:
            Result from the remote method call

        Raises:
            DeliveryError: no attempt to deliver the request succeeded
            HandlerError: the handler reported that the job failed
            JobAbandoned: the job did not complete within its maximum duration
        """
        run_id, due_at = _current_run()
        max_duration = self.settings.max_duration_for(handler_id, method_name)
        logger.info(
            f"Job triggered: {handler_id}.{method_name}",
            method="__call__",
            handler=handler_id,
            method_name=method_name,
            job_id=job_id,
            run_id=run_id,
        )
        logger.debug(f"Job params: {job_params}", method="__call__")

        record = None
        if self.execution_log:
            record = self.execution_log.record_start(
                job_id=job_id,
                handler_id=handler_id,
                method_name=method_name,
                max_attempts=self.max_retries,
                params=job_params,
                run_id=run_id,
                due_at=due_at,
            )

        request = {"method": method_name, "params": job_params or {}}
        if self.receives_completions:
            request[RUN_ID] = run_id
        # The run is waited for before the request leaves, so a report can
        # never arrive for a run the server does not know yet.
        waiter = self.runs.open(run_id, handler_id)
        try:
            report = await self._deliver_and_wait(
                handler_id, request, run_id, waiter, max_duration, record
            )
        except JobAbandoned as exc:
            self._abandon(run_id, record, str(exc))
            logger.error(str(exc), method="__call__", handler=handler_id, run_id=run_id)
            raise
        except asyncio.CancelledError:
            self._abandon(
                run_id,
                record,
                "The server stopped waiting for this run; its handler may still be working on it",
            )
            raise
        except Exception as exc:
            # Not delivered, or failed in a way nobody will report on.
            self.runs.release(run_id)
            if record is not None and record.status == "running":
                self.execution_log.record_error(record, str(exc), is_final=True)
            raise

        if report.outcome != OUTCOME_SUCCESS:
            logger.warning(
                f"Job failed on its handler: {report.error}",
                method="__call__",
                handler=handler_id,
                method_name=method_name,
                run_id=run_id,
            )
            raise HandlerError(f"Handler returned error: {report.error}")

        logger.info(
            "Job completed successfully",
            method="__call__",
            handler=handler_id,
            method_name=method_name,
            run_id=run_id,
            result_type=type(report.result).__name__,
        )
        return report.result

    async def _deliver_and_wait(
        self, handler_id, request, run_id, waiter, max_duration, record
    ) -> CompletionReport:
        """Deliver the request, however many attempts that takes, then wait for the end."""
        delay = self.base_delay
        for attempt in range(1, self.max_retries + 1):
            if record is not None:
                self.execution_log.record_attempt(record, attempt)
            try:
                reply = await self._deliver(handler_id, request, run_id, max_duration)
            except DeliveryError as exc:
                if waiter.done():
                    # The acknowledgement was lost and the report was not.
                    return waiter.result()
                final = attempt >= self.max_retries
                logger.warning(
                    f"Delivery failed (attempt {attempt}/{self.max_retries}): {exc}",
                    method="_deliver_and_wait",
                    handler=handler_id,
                    run_id=run_id,
                )
                if record is not None:
                    self.execution_log.record_error(record, str(exc), is_final=final)
                if final:
                    raise
                jitter = random.uniform(-self.jitter_factor, self.jitter_factor) * delay
                await asyncio.sleep(max(0.1, delay + jitter) if delay > 0 else 0)
                delay *= self.backoff_factor
                continue

            if not is_acknowledgement(reply, run_id):
                # The handler answered with the result: that is the completion.
                report = CompletionReport.from_direct_reply(run_id, handler_id, reply)
                self.runs.complete(report)
                return report

            logger.info(
                "Run acknowledged",
                method="_deliver_and_wait",
                handler=handler_id,
                run_id=run_id,
            )
            if record is not None:
                self.execution_log.record_acknowledged(record)

            try:
                async with asyncio.timeout(max_duration):
                    # Shielded: a timeout here ends the waiting, not the run.
                    return await asyncio.shield(waiter)
            except TimeoutError:
                raise JobAbandoned(
                    f"Handler '{handler_id}' acknowledged run {run_id} and did not report "
                    f"its completion within {max_duration:g} s; it may still be running"
                ) from None

        raise AssertionError("unreachable: the last attempt returns or raises")

    async def _deliver(
        self, handler_id: str, request: dict, run_id: str, max_duration: float
    ) -> Any:
        """Send the request once and return the handler's first reply.

        Raises:
            DeliveryError: the handler is not registered, did not accept the
                connection, or did not acknowledge in time.
            HandlerError: something answered, and not with JSON.
            JobAbandoned: a handler that answers with the result did not
                answer within the job's maximum duration.
        """
        address, protocol = self._target(handler_id)
        if RUN_ID not in request:
            # Sent without a run identity, so no handler will acknowledge it.
            protocol = PROTOCOL_DIRECT
        timeout = self.settings.delivery_timeout
        try:
            exchange = self._connect(address)
        except ConnectionError as exc:
            raise DeliveryError(str(exc)) from exc

        sent = False
        try:
            try:
                async with asyncio.timeout(timeout):
                    await exchange.send(request)
                    sent = True
                    return await exchange.receive()
            except TimeoutError:
                if not sent:
                    raise DeliveryError(
                        f"Handler '{handler_id}' at {address} did not accept a connection "
                        f"within {timeout:g} s"
                    ) from None
                if protocol >= PROTOCOL_ACKNOWLEDGED:
                    raise DeliveryError(
                        f"Handler '{handler_id}' at {address} did not acknowledge within "
                        f"{timeout:g} s"
                    ) from None

            # A handler that answers with the result has the request and is
            # working on it. Its answer comes back on this same socket.
            remaining = max_duration - timeout
            try:
                async with asyncio.timeout(max(remaining, 0)):
                    return await exchange.receive()
            except TimeoutError:
                raise JobAbandoned(
                    f"Handler '{handler_id}' was sent run {run_id} and did not "
                    f"answer within {max_duration:g} s; it may still be running"
                ) from None
        except DeliveryError:
            raise
        except ConnectionError as exc:
            raise DeliveryError(str(exc)) from exc
        except ValueError as exc:
            raise HandlerError(f"Handler '{handler_id}' sent a reply that is not JSON: {exc}") from exc
        finally:
            exchange.close()

    def _target(self, handler_id: str) -> tuple[str, int]:
        """The address a handler listens on and the protocol it registered with."""
        with self.registry_manager.lock:
            info = self.registry_manager.registry.get(handler_id)
            if info is not None:
                return info["address"], int(info.get("protocol") or PROTOCOL_DIRECT)
        raise DeliveryError(f"Handler '{handler_id}' not available or connection failed")

    def _abandon(self, run_id: str, record, reason: str) -> None:
        self.runs.release(run_id)
        if record is not None:
            self.execution_log.record_abandoned(record, reason)

    def _open_zmq_exchange(self, address: str) -> HandlerExchange:
        if self._zmq_context is None:
            self._zmq_context = zmq.asyncio.Context()
        return HandlerExchange(self._zmq_context, address)

    def close(self) -> None:
        """Close the sockets of requests still in flight, and their context."""
        if self._zmq_context is not None:
            self._zmq_context.destroy(linger=0)
            self._zmq_context = None


def _current_run() -> tuple[str, datetime | None]:
    """The identity of the run being started, and when it was due.

    A scheduled run takes APScheduler's own job id, the one its
    ``JobAcquired`` and ``JobReleased`` events carry, and the time its
    schedule fired for. A job added by hand, as a schedule's Run now adds
    one, has no such time. A run made outside a scheduler job, as
    ``/api/run_now`` makes one, is given an id of its own and no due time.
    """
    job = current_job.get(None)
    if job is None:
        return str(uuid4()), None
    return str(job.id), job.scheduled_fire_time
