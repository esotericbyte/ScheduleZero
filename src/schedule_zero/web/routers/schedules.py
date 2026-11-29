"""Scheduling a job, running one now, and listing and removing schedules."""
from datetime import datetime

from apscheduler import ScheduleLookupError, TaskLookupError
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
    ScheduleCreatedResponse,
    ScheduleListResponse,
    ScheduleRemovedResponse,
    ScheduleRequest,
    ScheduleSummary,
)

logger = get_logger(__name__, component="SchedulesAPI")

router = APIRouter(prefix="/api", tags=["schedules"])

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
        )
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
    schedules = [
        ScheduleSummary(
            id=schedule.id,
            next_fire_time=schedule.next_fire_time,
            trigger=str(schedule.trigger),
            args=list(schedule.args),
        )
        for schedule in await scheduler.get_schedules()
    ]
    return ScheduleListResponse(schedules=schedules, count=len(schedules))


@router.delete(
    "/schedules/{schedule_id}",
    response_model=ScheduleRemovedResponse,
    responses={404: {"model": ErrorResponse, "description": "No schedule has this id."}},
)
async def remove_schedule(
    schedule_id: str, scheduler: SchedulerDep
) -> ScheduleRemovedResponse:
    """Remove a schedule by its id."""
    # remove_schedule() is silent about an id it does not know, so ask first.
    try:
        await scheduler.get_schedule(schedule_id)
    except ScheduleLookupError:
        raise HTTPException(404, f"Schedule '{schedule_id}' not found")

    await scheduler.remove_schedule(schedule_id)
    logger.info(f"Removed schedule via API: {schedule_id}", method="remove_schedule")
    return ScheduleRemovedResponse(
        status="success",
        message=f"Schedule '{schedule_id}' removed",
        schedule_id=schedule_id,
    )
