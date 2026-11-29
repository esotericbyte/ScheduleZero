"""The FastAPI application: the JSON API that ``schedule_zero.server`` serves.

Nothing here starts a scheduler, opens a port or reads a file. ``create_app``
is handed the objects the server process already owns and answers with an
ASGI application over them.
"""
from importlib.metadata import version
from typing import Any

from apscheduler import AsyncScheduler
from fastapi import FastAPI

from ..handler_registry import RegistryManager
from ..job_execution_log import JobExecutionLog
from ..job_executor import JobExecutor
from .routers import executions, handlers, health, schedules


def _new_app() -> FastAPI:
    """The application with its routes and nothing to serve them from."""
    app = FastAPI(
        title="ScheduleZero",
        summary="Schedule and run jobs on remote handlers.",
        version=version("schedule-zero"),
    )
    for module in (health, handlers, schedules, executions):
        app.include_router(module.router)
    return app


def create_app(
    *,
    scheduler: AsyncScheduler,
    registry: RegistryManager,
    job_executor: JobExecutor,
    execution_log: JobExecutionLog,
    config: dict[str, Any] | None = None,
) -> FastAPI:
    """Build the API over a running server's components.

    Args:
        scheduler: the APScheduler scheduler, already entered with ``async with``
            and with the ``job_executor`` task configured on it.
        registry: the handler registry the ZMQ registration server writes to.
        job_executor: the callable that runs one job on a handler.
        execution_log: the in-memory log the executor records into.
        config: the instance's configuration, served at ``/api/config``.
    """
    app = _new_app()
    app.state.scheduler = scheduler
    app.state.registry = registry
    app.state.job_executor = job_executor
    app.state.execution_log = execution_log
    app.state.config = config if config is not None else {}
    return app


def openapi_schema() -> dict[str, Any]:
    """The API's OpenAPI document. It depends on the routes and schemas only."""
    return _new_app().openapi()
