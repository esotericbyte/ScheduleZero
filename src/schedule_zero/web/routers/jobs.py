"""The jobs in the scheduler's store, with how far the server has got with each."""
from typing import Any

from apscheduler import Job
from fastapi import APIRouter

from ..dependencies import ExecutionLogDep, RunTrackerDep, SchedulerDep
from .schedules import MANUAL_RUN_METADATA_KEY
from ..schemas import JobInfo, JobListResponse, JobState

router = APIRouter(prefix="/api", tags=["jobs"])


def _text_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _job_info(job: Job, record: dict | None, in_flight: bool) -> JobInfo:
    # A job of the server's one task carries the executor's arguments:
    # handler id, method name, parameters and the schedule's id.
    handler_id, method_name = (list(job.args) + [None, None])[:2]
    state: JobState
    if record is not None:
        state = record["status"]
    elif job.acquired_by is not None:
        state = "acquired"
    else:
        state = "pending"
    return JobInfo(
        id=str(job.id),
        task_id=job.task_id,
        schedule_id=job.schedule_id,
        manual_run_of=_text_or_none(job.metadata.get(MANUAL_RUN_METADATA_KEY)),
        handler_id=_text_or_none(handler_id),
        method_name=_text_or_none(method_name),
        scheduled_fire_time=job.scheduled_fire_time,
        created_at=job.created_at,
        acquired_by=job.acquired_by,
        acquired_until=job.acquired_until,
        state=state,
        attempt_number=record["attempt_number"] if record else None,
        max_attempts=record["max_attempts"] if record else None,
        dispatched_at=record["started_at"] if record else None,
        in_flight=in_flight,
    )


@router.get("/jobs", response_model=JobListResponse)
async def list_jobs(
    scheduler: SchedulerDep, execution_log: ExecutionLogDep, runs: RunTrackerDep
) -> JobListResponse:
    """Every job in the store: the runs that are due or under way.

    A job's id is the run identity of its dispatch, so its state comes from
    the execution log's record of that run. A run of a schedule started by
    hand is a scheduler job and is listed; a call through ``/api/run_now``
    is not, and only the execution log has it.
    """
    waited_for = runs.waited_for()
    jobs = [
        _job_info(job, execution_log.get_by_run(str(job.id)), str(job.id) in waited_for)
        for job in await scheduler.get_jobs()
    ]
    jobs.sort(key=lambda job: (job.scheduled_fire_time is None, job.scheduled_fire_time or job.created_at))
    return JobListResponse(jobs=jobs, count=len(jobs))
