"""
Job Execution Log

Captures job execution history for monitoring and analytics, in an
in-memory circular buffer that is empty after a restart.

Every change to a run's record is also written as one line of the run
trace: the logger ``schedule_zero.run_trace`` logs ``run_trace`` followed by
a JSON object holding the event, the run's identity and the time the record
holds for that event. The events are ``sent``, ``acknowledged``, ``retry``,
``finished`` and ``failed``. The trace goes wherever the server's log goes,
so it outlives the buffer.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from collections import deque
from dataclasses import dataclass, asdict
import threading

if TYPE_CHECKING:
    from .run_tracker import CompletionReport

# The longest summary of a result the log keeps beside the result itself.
RESULT_SUMMARY_LIMIT = 200

# The run trace: one line per change to a run's record.
RUN_TRACE_LOGGER = "schedule_zero.run_trace"
RUN_TRACE_MARKER = "run_trace"
_trace_logger = logging.getLogger(RUN_TRACE_LOGGER)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def trace_run(event: str, record: "JobExecutionRecord", at: Optional[datetime], **extra: Any) -> None:
    """Write one line of the run trace: ``run_trace {"event": ..., ...}``."""
    line = {
        "event": event,
        "run_id": record.run_id,
        "at": _iso(at),
        "job_id": record.job_id,
        "handler_id": record.handler_id,
        "method_name": record.method_name,
        "due_at": _iso(record.due_at),
        **extra,
    }
    _trace_logger.info(f"{RUN_TRACE_MARKER} {json.dumps(line, default=str)}")


def summarize_result(result: Any, limit: int = RESULT_SUMMARY_LIMIT) -> Optional[str]:
    """One line saying what a handler returned, cut to ``limit`` characters."""
    if result is None:
        return None
    try:
        text = json.dumps(result, default=str, sort_keys=True)
    except (TypeError, ValueError):
        text = repr(result)
    return text if len(text) <= limit else text[: limit - 3] + "..."


@dataclass
class JobExecutionRecord:
    """Record of a job execution attempt."""
    
    # Execution identifiers
    job_id: str
    handler_id: str
    method_name: str
    
    # Timing, by the server's clock: when the run was dispatched and when
    # the server learned how it ended.
    started_at: datetime
    completed_at: Optional[datetime] = None
    duration_ms: Optional[float] = None
    
    # Result
    # running, success, error, retry (a delivery failed and is tried again),
    # abandoned (the server stopped waiting; the handler may still be working)
    status: str = "running"
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    
    # Metadata
    # Which delivery attempt this is, out of how many are allowed. A request
    # that was delivered is not sent again, so a run is one call of the handler.
    attempt_number: int = 1
    max_attempts: int = 1
    params_summary: Optional[str] = None

    # The run's identity: sent with the request and returned in the
    # completion report. ``job_id`` is the schedule's and is shared by every
    # run of that schedule.
    run_id: Optional[str] = None
    result_summary: Optional[str] = None
    # When the work began and ended by the handler's clock, from its
    # completion report. Empty for a handler that answers with the result.
    handler_started_at: Optional[datetime] = None
    handler_ended_at: Optional[datetime] = None
    # The report arrived after the server had stopped waiting for it.
    reported_late: bool = False
    # When the run was due: the time its schedule fired for, from
    # APScheduler. Empty for a run started by hand.
    due_at: Optional[datetime] = None
    # When the handler's acknowledgement arrived, by the server's clock.
    # Empty for a handler that answers with the result.
    acknowledged_at: Optional[datetime] = None
    
    _TIMES = (
        'started_at', 'completed_at', 'handler_started_at', 'handler_ended_at',
        'due_at', 'acknowledged_at',
    )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary with ISO timestamps."""
        data = asdict(self)
        for name in self._TIMES:
            if data[name] is not None:
                data[name] = data[name].isoformat()
        return data


class JobExecutionLog:
    """
    In-memory circular buffer for job execution history.
    
    Thread-safe storage of recent job executions with queryable interface.
    """
    
    def __init__(self, max_size: int = 1000):
        """
        Initialize execution log.
        
        Args:
            max_size: Maximum number of records to keep in memory
        """
        self.max_size = max_size
        self._records = deque(maxlen=max_size)
        # The records in the buffer that carry a run identity, by that identity.
        self._by_run: Dict[str, JobExecutionRecord] = {}
        self._lock = threading.Lock()
        self._record_count = 0
    
    def record_start(
        self,
        job_id: str,
        handler_id: str,
        method_name: str,
        attempt_number: int = 1,
        max_attempts: int = 1,
        params: Optional[Dict] = None,
        run_id: Optional[str] = None,
        due_at: Optional[datetime] = None,
    ) -> JobExecutionRecord:
        """
        Record the start of a job execution.
        
        Args:
            job_id: APScheduler job ID
            handler_id: Handler identifier
            method_name: Method being called
            attempt_number: Current attempt (for retries)
            max_attempts: Maximum attempts configured
            params: Job parameters (will be summarized)
            run_id: The run's identity, by which its completion is recorded
            due_at: When the run was due, for a run its schedule fired
        
        Returns:
            JobExecutionRecord that can be updated
        """
        # Create params summary (truncate large values)
        params_summary = None
        if params:
            # Handle both dict and non-dict params
            if isinstance(params, dict):
                summary_parts = []
                for key, value in list(params.items())[:5]:  # First 5 params
                    value_str = str(value)
                    if len(value_str) > 50:
                        value_str = value_str[:47] + "..."
                    summary_parts.append(f"{key}={value_str}")
                params_summary = ", ".join(summary_parts)
                if len(params) > 5:
                    params_summary += f" (+{len(params) - 5} more)"
            else:
                # Non-dict params - just convert to string
                params_summary = str(params)[:100]
        
        record = JobExecutionRecord(
            job_id=job_id,
            handler_id=handler_id,
            method_name=method_name,
            started_at=datetime.now(timezone.utc),
            attempt_number=attempt_number,
            max_attempts=max_attempts,
            params_summary=params_summary,
            run_id=run_id,
            due_at=due_at,
        )
        
        with self._lock:
            if len(self._records) == self.max_size:
                # The append below pushes the oldest record out of the buffer.
                oldest = self._records[0]
                if self._by_run.get(oldest.run_id) is oldest:
                    del self._by_run[oldest.run_id]
            self._records.append(record)
            if run_id is not None:
                self._by_run[run_id] = record
            self._record_count += 1
        
        trace_run("sent", record, record.started_at, attempt=attempt_number)
        return record

    def record_attempt(self, record: JobExecutionRecord, attempt_number: int):
        """Mark the start of a delivery attempt of a run."""
        record.attempt_number = attempt_number
        record.status = "running"
        record.completed_at = None
        record.duration_ms = None
        record.error = None
        if attempt_number > 1:
            # The first attempt was traced as sent when the record began.
            trace_run("sent", record, datetime.now(timezone.utc), attempt=attempt_number)

    def record_acknowledged(self, record: JobExecutionRecord):
        """Mark that the handler acknowledged the run: it has taken it on."""
        with self._lock:
            record.acknowledged_at = datetime.now(timezone.utc)
        trace_run("acknowledged", record, record.acknowledged_at, attempt=record.attempt_number)

    def record_completion(self, report: CompletionReport, late: bool = False) -> bool:
        """Write how a run ended into its record.

        This is the one write a completion makes, whether a handler reported
        it or answered with the result directly. A store that keeps runs
        durably replaces this function and nothing else.

        Args:
            report: The run's identity, outcome, result or error, and the
                handler's own start and end times.
            late: The server had already stopped waiting for this run.

        Returns:
            False when the log no longer holds a record of the run.
        """
        with self._lock:
            record = self._by_run.get(report.run_id)
            if record is None:
                return False
            error = None
            if report.outcome != "success":
                error = f"Handler returned error: {report.error}"
            self._close(record, report.outcome, error)
            record.result = report.result
            record.result_summary = summarize_result(report.result)
            record.handler_started_at = report.started_at
            record.handler_ended_at = report.ended_at
            record.reported_late = late
        self._trace_end(
            record,
            handler_started_at=_iso(record.handler_started_at),
            handler_ended_at=_iso(record.handler_ended_at),
            late=late,
        )
        return True

    @staticmethod
    def _trace_end(record: JobExecutionRecord, **extra: Any) -> None:
        """Trace how a run ended: ``finished`` on success, otherwise ``failed``."""
        trace_run(
            "finished" if record.status == "success" else "failed",
            record,
            record.completed_at,
            status=record.status,
            error=record.error,
            **extra,
        )

    def record_abandoned(self, record: JobExecutionRecord, reason: str):
        """Mark a run the server has stopped waiting for.

        The handler may still be working on it, and a report that arrives
        later is still written, by ``record_completion``.
        """
        with self._lock:
            self._close(record, "abandoned", reason)
        self._trace_end(record)

    @staticmethod
    def _close(record: JobExecutionRecord, status: str, error: Optional[str]):
        record.completed_at = datetime.now(timezone.utc)
        record.duration_ms = (
            (record.completed_at - record.started_at).total_seconds() * 1000
        )
        record.status = status
        record.error = error
    
    def record_success(
        self,
        record: JobExecutionRecord,
        result: Optional[Dict] = None
    ):
        """
        Mark a job execution as successful.
        
        Args:
            record: The execution record to update
            result: Result dict from handler
        """
        record.completed_at = datetime.now(timezone.utc)
        record.duration_ms = (
            (record.completed_at - record.started_at).total_seconds() * 1000
        )
        record.status = "success"
        record.result = result
        record.result_summary = summarize_result(result)
        self._trace_end(record)
    
    def record_error(
        self,
        record: JobExecutionRecord,
        error: str,
        is_final: bool = True
    ):
        """
        Mark a job execution as failed.
        
        Args:
            record: The execution record to update
            error: Error message
            is_final: Whether this was the final attempt
        """
        record.completed_at = datetime.now(timezone.utc)
        record.duration_ms = (
            (record.completed_at - record.started_at).total_seconds() * 1000
        )
        record.status = "error" if is_final else "retry"
        record.error = error
        if is_final:
            self._trace_end(record)
        else:
            trace_run("retry", record, record.completed_at, attempt=record.attempt_number, error=error)
    
    def get_recent(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Get recent job execution records.
        
        Args:
            limit: Maximum number of records to return
        
        Returns:
            List of execution records as dicts (newest first)
        """
        with self._lock:
            records = list(self._records)
        
        # Reverse to get newest first
        records.reverse()
        
        return [record.to_dict() for record in records[:limit]]
    
    def get_by_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """The record of one run, by its identity, while it is in the buffer."""
        with self._lock:
            record = self._by_run.get(run_id)
            return record.to_dict() if record is not None else None

    def latest_by_job(self) -> Dict[str, Dict[str, Any]]:
        """The newest record of each job id in the buffer, by job id.

        A schedule's runs all carry the schedule's id as their job id, so
        this is each schedule's last run that the buffer still holds.
        """
        with self._lock:
            latest = {record.job_id: record for record in self._records}
        return {job_id: record.to_dict() for job_id, record in latest.items()}

    def get_by_handler(
        self,
        handler_id: str,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Get executions for a specific handler.
        
        Args:
            handler_id: Handler identifier
            limit: Maximum records to return
        
        Returns:
            List of execution records (newest first)
        """
        with self._lock:
            records = [r for r in self._records if r.handler_id == handler_id]
        
        records.reverse()
        return [record.to_dict() for record in records[:limit]]
    
    def get_by_job(
        self,
        job_id: str,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """
        Get executions for a specific job.
        
        Args:
            job_id: APScheduler job ID
            limit: Maximum records to return
        
        Returns:
            List of execution records (newest first)
        """
        with self._lock:
            records = [r for r in self._records if r.job_id == job_id]
        
        records.reverse()
        return [record.to_dict() for record in records[:limit]]
    
    def get_errors(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Get recent failed executions.
        
        Args:
            limit: Maximum records to return
        
        Returns:
            List of error records (newest first)
        """
        with self._lock:
            records = [r for r in self._records if r.status == "error"]
        
        records.reverse()
        return [record.to_dict() for record in records[:limit]]
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get execution statistics.
        
        Returns:
            Dict with success rates, error counts, etc.
        """
        with self._lock:
            records = list(self._records)
        
        total = len(records)
        if total == 0:
            return {
                "total_executions": 0,
                "success_count": 0,
                "error_count": 0,
                "success_rate": 0.0,
                "avg_duration_ms": 0.0
            }
        
        success_count = sum(1 for r in records if r.status == "success")
        error_count = sum(1 for r in records if r.status == "error")
        abandoned_count = sum(1 for r in records if r.status == "abandoned")
        
        # Calculate average duration for completed jobs
        completed = [r for r in records if r.duration_ms is not None]
        avg_duration = (
            sum(r.duration_ms for r in completed) / len(completed)
            if completed else 0.0
        )
        
        # Handler stats
        handler_stats = {}
        for record in records:
            if record.handler_id not in handler_stats:
                handler_stats[record.handler_id] = {
                    "total": 0,
                    "success": 0,
                    "error": 0
                }
            
            handler_stats[record.handler_id]["total"] += 1
            if record.status == "success":
                handler_stats[record.handler_id]["success"] += 1
            elif record.status == "error":
                handler_stats[record.handler_id]["error"] += 1
        
        return {
            "total_executions": total,
            "lifetime_executions": self._record_count,
            "success_count": success_count,
            "error_count": error_count,
            "abandoned_count": abandoned_count,
            "success_rate": (success_count / total) * 100 if total > 0 else 0.0,
            "avg_duration_ms": avg_duration,
            "by_handler": handler_stats,
            "buffer_size": self.max_size,
            "buffer_utilization": (total / self.max_size) * 100
        }
    
    def clear(self):
        """Clear all execution records."""
        with self._lock:
            self._records.clear()
            self._by_run.clear()
