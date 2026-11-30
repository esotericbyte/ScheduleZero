"""Scheduling a job, running one now, and listing, pausing, resuming,
running and removing schedules."""
from datetime import datetime

from apscheduler import (
    AsyncScheduler,
    CoalescePolicy,
    ConflictingIdError,
    ConflictPolicy,
    Schedule,
    ScheduleLookupError,
    TaskLookupError,
)
from fastapi import APIRouter, HTTPException

from ...handler_registry import RegistryManager
from ...logging_config import get_logger
from ..dependencies import (
    JOB_EXECUTOR_TASK_ID,
    JobExecutorDep,
    RegistryDep,
    SchedulerDep,
)
from ..schemas import (
    ErrorResponse,
    JobTarget,
    RunNowRequest,
    RunNowResponse,
    RunQueuedResponse,
    ScheduleCreatedResponse,
    ScheduleListResponse,
    ScheduleRemovedResponse,
    ScheduleRequest,
    ScheduleSummary,
)

logger = get_logger(__name__, component="SchedulesAPI")

router = APIRouter(prefix="/api", tags=["schedules"])

_NOT_FOUND = {404: {"model": ErrorResponse, "description": "No schedule has this id."}}

# A run started by hand is marked so in its job's metadata, with the
# schedule it was started from: the job itself belongs to no schedule.
MANUAL_RUN_METADATA_KEY = "manual_run_of"

_TARGET_ERRORS = {
    400: {"model": ErrorResponse, "description": "The handler does not expose the method."},
    404: {"model": ErrorResponse, "description": "The handler is not registered."},
}


def _require_target(registry: RegistryManager, target: JobTarget) -> None:
    """Refuse a job whose handler is not registered or lacks the method."""
    with registry.lock:
        handler_info = registry.registry.get(target.handler_id)
        methods = list(handler_info["methods"]) if handler_info else []

    if not handler_info:
        raise HTTPException(404, f"Handler '{target.handler_id}' not registered.")
    if target.job_method not in methods:
        raise HTTPException(
            400,
            f"Method '{target.job_method}' not exposed by handler '{target.handler_id}'.",
        )


@router.post(
    "/schedule",
    status_code=201,
    response_model=ScheduleCreatedResponse,
    responses={
        **_TARGET_ERRORS,
        409: {
            "model": ErrorResponse,
            "description": "A schedule has this id and `conflict_policy` is `exception`.",
        },
        500: {"model": ErrorResponse, "description": "The job executor task is not configured."},
    },
)
async def schedule_job(
    body: ScheduleRequest, registry: RegistryDep, scheduler: SchedulerDep
) -> ScheduleCreatedResponse:
    """Schedule a handler method on a date, interval or cron trigger."""
    _require_target(registry, body)

    job_id = body.job_id or (
        f"{body.handler_id}_{body.job_method}_{datetime.now().timestamp()}"
    )
    try:
        # The arguments are JobExecutor.__call__'s, in its order.
        schedule_id = await scheduler.add_schedule(
            JOB_EXECUTOR_TASK_ID,
            trigger=body.trigger.to_trigger(),
            args=[body.handler_id, body.job_method, body.job_params, job_id],
            id=job_id,
            misfire_grace_time=body.misfire_grace_time,
            coalesce=CoalescePolicy[body.coalesce],
            conflict_policy=ConflictPolicy[body.conflict_policy],
        )
    except ConflictingIdError:
        raise HTTPException(409, f"Schedule '{job_id}' already exists.")
    except TaskLookupError:
        logger.error("Job executor task not found", method="schedule_job", exc_info=True)
        raise HTTPException(500, "Internal error: Target task function not found.")

    logger.info(
        f"Scheduled job via API: ID={schedule_id}, Handler={body.handler_id}, "
        f"Method={body.job_method}",
        method="schedule_job",
    )
    return ScheduleCreatedResponse(status="success", job_id=schedule_id)


@router.post(
    "/run_now",
    response_model=RunNowResponse,
    responses={
        **_TARGET_ERRORS,
        500: {"model": ErrorResponse, "description": "The handler failed or did not answer."},
    },
)
async def run_now(
    body: RunNowRequest, registry: RegistryDep, job_executor: JobExecutorDep
) -> RunNowResponse:
    """Call a handler method at once and answer with what it returned."""
    _require_target(registry, body)

    immediate_job_id = (
        f"immediate_{body.handler_id}_{body.job_method}_{datetime.now().timestamp()}"
    )
    try:
        result = await job_executor(
            body.handler_id, body.job_method, body.job_params, immediate_job_id
        )
    except Exception as exc:
        logger.error(f"Failed to execute job immediately: {exc}", method="run_now", exc_info=True)
        raise HTTPException(500, f"Failed to execute job: {exc}")

    logger.info(
        f"Executed job immediately via API: Handler={body.handler_id}, "
        f"Method={body.job_method}",
        method="run_now",
    )
    return RunNowResponse(
        status="success",
        result=result,
        message=f"Job executed on handler '{body.handler_id}'",
    )


@router.get("/schedules", response_model=ScheduleListResponse)
async def list_schedules(scheduler: SchedulerDep) -> ScheduleListResponse:
    """Every schedule in the store."""
    schedules = [_summary(schedule) for schedule in await scheduler.get_schedules()]
    return ScheduleListResponse(schedules=schedules, count=len(schedules))


def _summary(schedule: Schedule) -> ScheduleSummary:
    grace = schedule.misfire_grace_time
    return ScheduleSummary(
        id=schedule.id,
        next_fire_time=schedule.next_fire_time,
        last_fire_time=schedule.last_fire_time,
        paused=schedule.paused,
        trigger=str(schedule.trigger),
        args=list(schedule.args),
        misfire_grace_time=grace.total_seconds() if grace is not None else None,
        coalesce=schedule.coalesce.name,
    )


async def _existing(scheduler: AsyncScheduler, schedule_id: str) -> Schedule:
    try:
        return await scheduler.get_schedule(schedule_id)
    except ScheduleLookupError:
        raise HTTPException(404, f"Schedule '{schedule_id}' not found")


@router.post(
    "/schedules/{schedule_id}/pause",
    response_model=ScheduleSummary,
    responses=_NOT_FOUND,
)
async def pause_schedule(schedule_id: str, scheduler: SchedulerDep) -> ScheduleSummary:
    """Stop a schedule firing until it is resumed. Pausing a paused schedule changes nothing."""
    await _existing(scheduler, schedule_id)
    await scheduler.pause_schedule(schedule_id)
    logger.info(f"Paused schedule via API: {schedule_id}", method="pause_schedule")
    return _summary(await _existing(scheduler, schedule_id))


@router.post(
    "/schedules/{schedule_id}/resume",
    response_model=ScheduleSummary,
    responses=_NOT_FOUND,
)
async def resume_schedule(schedule_id: str, scheduler: SchedulerDep) -> ScheduleSummary:
    """Let a paused schedule fire again, from now on.

    A run time that passed while the schedule was paused is not made up:
    the schedule's next run is its first run time from now.
    """
    await _existing(scheduler, schedule_id)
    await scheduler.unpause_schedule(schedule_id, resume_from="now")
    logger.info(f"Resumed schedule via API: {schedule_id}", method="resume_schedule")
    return _summary(await _existing(scheduler, schedule_id))


@router.post(
    "/schedules/{schedule_id}/run",
    status_code=202,
    response_model=RunQueuedResponse,
    responses=_NOT_FOUND,
)
async def run_schedule_now(schedule_id: str, scheduler: SchedulerDep) -> RunQueuedResponse:
    """Run a schedule's job once, now, as a scheduler job like any other.

    The job is handed to the scheduler and the request does not wait for
    it. The schedule's own run times are unchanged, and a paused schedule
    can be run this way.
    """
    schedule = await _existing(scheduler, schedule_id)
    job_id = await scheduler.add_job(
        schedule.task_id,
        args=schedule.args,
        kwargs=schedule.kwargs,
        metadata={MANUAL_RUN_METADATA_KEY: schedule_id},
    )
    logger.info(
        f"Queued a run of schedule via API: {schedule_id}, job {job_id}",
        method="run_schedule_now",
    )
    return RunQueuedResponse(status="queued", schedule_id=schedule_id, job_id=str(job_id))


@router.delete(
    "/schedules/{schedule_id}",
    response_model=ScheduleRemovedResponse,
    responses=_NOT_FOUND,
)
async def remove_schedule(
    schedule_id: str, scheduler: SchedulerDep
) -> ScheduleRemovedResponse:
    """Remove a schedule by its id."""
    # remove_schedule() is silent about an id it does not know, so ask first.
    await _existing(scheduler, schedule_id)

    await scheduler.remove_schedule(schedule_id)
    logger.info(f"Removed schedule via API: {schedule_id}", method="remove_schedule")
    return ScheduleRemovedResponse(
        status="success",
        message=f"Schedule '{schedule_id}' removed",
        schedule_id=schedule_id,
    )
