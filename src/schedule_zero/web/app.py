"""The FastAPI application: the JSON API that ``schedule_zero.server`` serves,
and the built interface beside it.

Nothing here starts a scheduler or opens a port. ``create_app`` is handed the
objects the server process already owns and answers with an ASGI application
over them.
"""
import os
from importlib.metadata import version
from pathlib import Path
from typing import Any

from apscheduler import AsyncScheduler
from fastapi import FastAPI

from ..handler_registry import RegistryManager
from ..job_execution_log import JobExecutionLog
from ..job_executor import JobExecutor
from ..logging_config import get_logger
from .routers import about, executions, handlers, health, jobs, schedules

logger = get_logger(__name__, component="WebApp")

# The page the interface's build writes, which every path that is not a file
# is answered with.
FRONTEND_SHELL = "index.html"


def _new_app() -> FastAPI:
    """The application with its routes and nothing to serve them from."""
    app = FastAPI(
        title="ScheduleZero",
        summary="Schedule and run jobs on remote handlers.",
        version=version("schedule-zero"),
    )
    for module in (health, about, handlers, jobs, schedules, executions):
        app.include_router(module.router)
    return app


def serve_frontend(app: FastAPI, directory: str | os.PathLike[str]) -> bool:
    """Serve the interface built into ``directory`` at ``/``, if it is there.

    The routes above are asked first, so no API path changes. A path that is
    a file in the directory answers with the file; any other path answers
    with the shell when the request asks for HTML, which is what a browser
    following a link into the app does, and with a 404 when it does not, so
    a missing script is never answered with a page.

    Returns whether the interface is served. A directory that holds no build
    is not an error: the API is served without it.
    """
    if not (Path(directory) / FRONTEND_SHELL).is_file():
        logger.warning(
            f"No built interface in '{directory}': serving the API only. "
            "Build it with `npm ci && npm run build` in frontend/.",
            method="serve_frontend",
        )
        return False
    app.frontend("/", directory=directory, fallback=FRONTEND_SHELL)
    logger.info(f"Serving the interface from '{directory}'", method="serve_frontend")
    return True


def create_app(
    *,
    scheduler: AsyncScheduler,
    registry: RegistryManager,
    job_executor: JobExecutor,
    execution_log: JobExecutionLog,
    config: dict[str, Any] | None = None,
    frontend_dir: str | os.PathLike[str] | None = None,
) -> FastAPI:
    """Build the API over a running server's components.

    Args:
        scheduler: the APScheduler scheduler, already entered with ``async with``
            and with the ``job_executor`` task configured on it.
        registry: the handler registry the ZMQ registration server writes to.
        job_executor: the callable that runs one job on a handler.
        execution_log: the in-memory log the executor records into.
        config: the instance's configuration, served at ``/api/config``.
        frontend_dir: the directory the interface was built into, served at
            ``/``. Left out, or holding no build, only the API is served.
    """
    app = _new_app()
    app.state.scheduler = scheduler
    app.state.registry = registry
    app.state.job_executor = job_executor
    app.state.execution_log = execution_log
    app.state.config = config if config is not None else {}
    if frontend_dir is not None:
        serve_frontend(app, frontend_dir)
    return app


def openapi_schema() -> dict[str, Any]:
    """The API's OpenAPI document. It depends on the routes and schemas only."""
    return _new_app().openapi()
