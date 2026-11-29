"""Health and server configuration."""
from typing import Any

from fastapi import APIRouter

from ..dependencies import ConfigDep
from ..schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["server"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Say that the HTTP server answers. It says nothing yet of the scheduler."""
    return HealthResponse(status="ok", service="ScheduleZero")


@router.get("/config")
async def server_config(config: ConfigDep) -> dict[str, Any]:
    """The instance's configuration file, as loaded."""
    return config
