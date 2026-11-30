"""Runs in flight: who is waiting for each one, and how each one ended.

A run is opened when the server dispatches a job and is completed by a
report, which a handler sends to the registration socket. The tracker is what
that socket hands a report to. It decides whether the report is for a run the
server dispatched, writes it through the one function it was given, and wakes
the coroutine that is holding the scheduler's job open.

Everything here is in memory. A server that restarts has forgotten the runs
it dispatched, and refuses their reports as unknown.
"""
import asyncio
import enum
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .dispatch_protocol import OUTCOME_ERROR, OUTCOME_SUCCESS
from .logging_config import get_logger

logger = get_logger(__name__, component="RunTracker")

# How many runs that are no longer waited for the tracker remembers, so that
# a late report is still recorded and a second one is refused.
DEFAULT_REMEMBERED_RUNS = 1000


class CompletionReport(BaseModel):
    """How one run ended, as its handler tells it."""

    # A handler written against a later protocol may say more.
    model_config = ConfigDict(extra="ignore")

    run_id: str = Field(min_length=1)
    handler_id: str = Field(min_length=1)
    outcome: Literal["success", "error"]
    result: Any = None
    error: str | None = None
    # By the handler's clock.
    started_at: datetime | None = None
    ended_at: datetime | None = None

    @classmethod
    def from_direct_reply(cls, run_id: str, handler_id: str, reply: Any) -> "CompletionReport":
        """The report of a handler that answered the request with the result."""
        failed = isinstance(reply, dict) and reply.get("success") is False
        return cls(
            run_id=run_id,
            handler_id=handler_id,
            outcome=OUTCOME_ERROR if failed else OUTCOME_SUCCESS,
            result=reply,
            error=str(reply.get("error", "Unknown error")) if failed else None,
        )


class Receipt(enum.Enum):
    """What became of a report."""

    RECORDED = "recorded"
    # Recorded, though the server had stopped waiting for the run.
    RECORDED_LATE = "recorded_late"
    UNKNOWN_RUN = "unknown_run"
    WRONG_HANDLER = "wrong_handler"
    ALREADY_COMPLETED = "already_completed"

    @property
    def accepted(self) -> bool:
        return self in (Receipt.RECORDED, Receipt.RECORDED_LATE)


class _State(enum.Enum):
    WAITED_FOR = "waited_for"
    # Nothing waits for the run any more; a report is still recorded, as late.
    RELEASED = "released"
    COMPLETED = "completed"


@dataclass
class _Run:
    handler_id: str
    state: _State
    waiter: asyncio.Future | None


WriteCompletion = Callable[[CompletionReport, bool], Any]


class RunTracker:
    """The runs a server has dispatched and has not yet forgotten."""

    def __init__(
        self,
        write_completion: WriteCompletion | None = None,
        remembered_runs: int = DEFAULT_REMEMBERED_RUNS,
    ) -> None:
        """
        Args:
            write_completion: called with each accepted report and whether it
                is late. It is the only place a completion is written, so a
                durable store of runs is put here.
            remembered_runs: how many runs nothing waits for are remembered.
        """
        self._write_completion = write_completion
        self._remembered_runs = remembered_runs
        self._runs: OrderedDict[str, _Run] = OrderedDict()
        # The registration socket is served on the event loop today. The lock
        # is for a receiver that is not.
        self._lock = threading.Lock()

    def open(self, run_id: str, handler_id: str) -> "asyncio.Future[CompletionReport]":
        """Start waiting for a run. The future resolves to its report."""
        waiter = asyncio.get_running_loop().create_future()
        with self._lock:
            self._runs[run_id] = _Run(handler_id, _State.WAITED_FOR, waiter)
            self._runs.move_to_end(run_id)
            self._forget_old_runs()
        return waiter

    def release(self, run_id: str) -> None:
        """Stop waiting for a run that has not been completed.

        Its handler may still be working, or may never have received it. A
        report that arrives later is recorded as late.
        """
        with self._lock:
            run = self._runs.get(run_id)
            if run is not None and run.state is _State.WAITED_FOR:
                run.state = _State.RELEASED
                run.waiter = None
                self._forget_old_runs()

    def is_open(self, run_id: str) -> bool:
        """Say whether a coroutine is waiting for this run."""
        with self._lock:
            run = self._runs.get(run_id)
            return run is not None and run.state is _State.WAITED_FOR

    def waited_for(self) -> dict[str, str]:
        """Every run a coroutine is waiting for, as run id to handler id.

        A run is waited for from just before its request is sent until it is
        completed or released, so this includes runs still being delivered.
        """
        with self._lock:
            return {
                run_id: run.handler_id
                for run_id, run in self._runs.items()
                if run.state is _State.WAITED_FOR
            }

    def complete(self, report: CompletionReport) -> Receipt:
        """Take in a report: decide, write, and wake whoever waits."""
        with self._lock:
            run = self._runs.get(report.run_id)
            if run is None:
                return Receipt.UNKNOWN_RUN
            if run.handler_id != report.handler_id:
                return Receipt.WRONG_HANDLER
            if run.state is _State.COMPLETED:
                return Receipt.ALREADY_COMPLETED
            late = run.state is _State.RELEASED
            waiter, run.waiter = run.waiter, None
            run.state = _State.COMPLETED
            self._forget_old_runs()

        if self._write_completion is not None:
            try:
                self._write_completion(report, late)
            except Exception:
                # The run did end, and its job must not stay open because the
                # record of it could not be written.
                logger.error(
                    f"Could not record the completion of run {report.run_id}",
                    method="complete",
                    exc_info=True,
                )
        if waiter is not None:
            waiter.get_loop().call_soon_threadsafe(_resolve, waiter, report)
        return Receipt.RECORDED_LATE if late else Receipt.RECORDED

    def receive(self, params: Any) -> dict:
        """Answer a ``report_completion`` message from the registration socket."""
        try:
            report = CompletionReport.model_validate(params)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(part) for part in error['loc']) or 'report'}: {error['msg']}"
                for error in exc.errors()
            )
            logger.warning(f"Refused a completion report: {problems}", method="receive")
            return {"success": False, "error": f"Invalid completion report: {problems}"}

        receipt = self.complete(report)
        if receipt.accepted:
            logger.info(
                f"Completion of run {report.run_id} {receipt.value}",
                method="receive",
                handler=report.handler_id,
                outcome=report.outcome,
            )
            return {"success": True, "run_id": report.run_id, "status": receipt.value}

        error = {
            Receipt.UNKNOWN_RUN: f"Unknown run: {report.run_id}",
            Receipt.WRONG_HANDLER: f"Run {report.run_id} was not sent to handler '{report.handler_id}'",
            Receipt.ALREADY_COMPLETED: f"Run {report.run_id} has already been completed",
        }[receipt]
        logger.warning(
            f"Refused a completion report: {error}", method="receive", handler=report.handler_id
        )
        return {"success": False, "run_id": report.run_id, "status": receipt.value, "error": error}

    def _forget_old_runs(self) -> None:
        """Drop the oldest runs nothing waits for, beyond the number kept."""
        idle = [run_id for run_id, run in self._runs.items() if run.state is not _State.WAITED_FOR]
        for run_id in idle[: max(0, len(idle) - self._remembered_runs)]:
            del self._runs[run_id]


def _resolve(waiter: "asyncio.Future[CompletionReport]", report: CompletionReport) -> None:
    if not waiter.done():
        waiter.set_result(report)
