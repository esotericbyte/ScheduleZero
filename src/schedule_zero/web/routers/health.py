"""Health and server configuration."""
import asyncio
from datetime import datetime, timezone
from typing import Any

from apscheduler import AsyncScheduler, RunState, Schedule
from fastapi import APIRouter, Response

from ...job_execution_log import JobExecutionLog
from ..dependencies import STORE_CHECK_TIMEOUT_S, ConfigDep, ExecutionLogDep, SchedulerDep
from ..schemas import HealthResponse, ScheduleHealth, ScheduleLastRun

router = APIRouter(prefix="/api", tags=["server"])


async def _store_answers(scheduler: AsyncScheduler) -> bool:
    """Ask the scheduler's data store for its tasks, a small query."""
    try:
        async with asyncio.timeout(STORE_CHECK_TIMEOUT_S):
            await scheduler.get_tasks()
    except Exception:
        return False
    return True


async def _schedules(scheduler: AsyncScheduler) -> list[Schedule] | None:
    """Every schedule in the store, or None when the store does not answer."""
    try:
        async with asyncio.timeout(STORE_CHECK_TIMEOUT_S):
            return list(await scheduler.get_schedules())
    except Exception:
        return None


def _schedule_health(schedules: list[Schedule], execution_log: JobExecutionLog) -> list[ScheduleHealth]:
    latest = execution_log.latest_by_job()
    return [
        ScheduleHealth(
            id=schedule.id,
            next_fire_time=schedule.next_fire_time,
            last_run=ScheduleLastRun.model_validate(latest[schedule.id])
            if schedule.id in latest
            else None,
        )
        for schedule in sorted(schedules, key=lambda schedule: schedule.id)
    ]


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        503: {
            "model": HealthResponse,
            "description": "The scheduler is not started, or its data store does not answer.",
        }
    },
)
async def health(
    scheduler: SchedulerDep, execution_log: ExecutionLogDep, response: Response
) -> HealthResponse:
    """Say whether jobs can run, and how each schedule's last run went.

    Jobs can run when the scheduler is started and its store answers.
    """
    checked_at = datetime.now(timezone.utc)
    state = scheduler.state
    store_ok = await _store_answers(scheduler)
    schedules = await _schedules(scheduler) if store_ok else None
    healthy = state is RunState.started and store_ok
    if not healthy:
        response.status_code = 503
    return HealthResponse(
        status="ok" if healthy else "unavailable",
        service="ScheduleZero",
        scheduler=state.name,
        store="ok" if store_ok else "unreachable",
        checked_at=checked_at,
        schedules=_schedule_health(schedules, execution_log) if schedules is not None else None,
    )


@router.get("/config")
async def server_config(config: ConfigDep) -> dict[str, Any]:
    """The instance's configuration file, as loaded."""
    return config
