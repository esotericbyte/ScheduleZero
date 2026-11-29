"""Health and server configuration."""
import asyncio
from typing import Any

from apscheduler import AsyncScheduler, RunState
from fastapi import APIRouter, Response

from ..dependencies import STORE_CHECK_TIMEOUT_S, ConfigDep, SchedulerDep
from ..schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["server"])


async def _store_answers(scheduler: AsyncScheduler) -> bool:
    """Ask the scheduler's data store for its tasks, a small query."""
    try:
        async with asyncio.timeout(STORE_CHECK_TIMEOUT_S):
            await scheduler.get_tasks()
    except Exception:
        return False
    return True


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
async def health(scheduler: SchedulerDep, response: Response) -> HealthResponse:
    """Say whether jobs can run: the scheduler is started and its store answers."""
    state = scheduler.state
    store_ok = await _store_answers(scheduler)
    healthy = state is RunState.started and store_ok
    if not healthy:
        response.status_code = 503
    return HealthResponse(
        status="ok" if healthy else "unavailable",
        service="ScheduleZero",
        scheduler=state.name,
        store="ok" if store_ok else "unreachable",
    )


@router.get("/config")
async def server_config(config: ConfigDep) -> dict[str, Any]:
    """The instance's configuration file, as loaded."""
    return config
