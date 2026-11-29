"""The ScheduleZero server process.

``python -m schedule_zero.server`` runs the scheduler, the ZMQ registration
server and the HTTP API in one process, on one event loop, inside one
``asyncio.run``. The HTTP API is the FastAPI application of
``schedule_zero.web``, served by uvicorn.

The process owns SIGINT and SIGTERM. Either one stops uvicorn, the scheduler
and the ZMQ registration server, and the process exits 0. A start that fails,
because a port is taken or the data store cannot be opened, exits 1, and so
does a component that fails later.
"""
import asyncio
import contextlib
import os
import signal
import socket
import sys
from collections.abc import Iterator

import uvicorn
from apscheduler import AsyncScheduler
from apscheduler.datastores.sqlalchemy import SQLAlchemyDataStore
from fastapi import FastAPI
from uvicorn.server import HANDLED_SIGNALS

from .app_configuration import load_config
from .deployment_config import (
    DeploymentConfig,
    get_deployment_config,
    print_deployment_info,
)
from .dispatch_settings import DispatchSettings
from .handler_registry import RegistryManager
from .job_execution_log import JobExecutionLog
from .job_executor import JobExecutor
from .local_job_executor import LoopSafeJobExecutor
from .logging_config import get_logger, setup_logging
from .web.app import create_app
from .web.dependencies import JOB_EXECUTOR_TASK_ID
from .zmq_registration_server import ZMQRegistrationServer

logger = get_logger(__name__, component="Server")

# How long the ZMQ registration server is given to bind its address.
ZMQ_BIND_TIMEOUT_S = 5.0


class StartupError(Exception):
    """A component could not start."""


class _Server(uvicorn.Server):
    """uvicorn's server, leaving the process's signal handlers alone.

    ``uvicorn.Server.serve`` installs its own SIGINT and SIGTERM handlers
    for as long as it runs. This process handles both itself, for its whole
    life, and tells uvicorn to exit through ``should_exit``.
    """

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


@contextlib.contextmanager
def _stop_on_signals(stop: asyncio.Event) -> Iterator[None]:
    """Set ``stop`` on a termination signal, for as long as the block runs."""
    loop = asyncio.get_running_loop()

    def received(sig: int) -> None:
        logger.info(f"Received {signal.Signals(sig).name}, stopping", method="_stop_on_signals")
        stop.set()

    def on_signal(sig: int, frame: object) -> None:
        # A signal handler runs between two bytecodes of whatever the main
        # thread was doing, so it only hands the work to the loop.
        loop.call_soon_threadsafe(received, sig)

    previous = {sig: signal.signal(sig, on_signal) for sig in HANDLED_SIGNALS}
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _bind_http(host: str, port: int) -> socket.socket:
    """Bind and listen on the HTTP address, before anything else is started."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        return socket.create_server((host, port), family=family)
    except OSError as exc:
        raise StartupError(f"cannot listen for HTTP on {host}:{port}: {exc}") from exc


async def _start_registration_server(server: ZMQRegistrationServer) -> None:
    """Start the ZMQ registration server and wait until it has bound."""
    server.start(asyncio.get_running_loop())
    failure = StartupError(f"cannot listen for handler registrations on {server.address}")
    try:
        async with asyncio.timeout(ZMQ_BIND_TIMEOUT_S):
            # The server binds inside its task, and reports a failed bind by
            # logging it and ending the task.
            while not server.running:
                if server.task.done():
                    raise failure
                await asyncio.sleep(0.01)
    except TimeoutError:
        raise failure from None


async def _serve_http(server: uvicorn.Server, http_socket: socket.socket, stop: asyncio.Event) -> None:
    """Serve on ``http_socket`` until ``stop`` is set."""

    async def exit_on_stop() -> None:
        await stop.wait()
        server.should_exit = True

    watcher = asyncio.create_task(exit_on_stop())
    try:
        await server.serve(sockets=[http_socket])
    finally:
        watcher.cancel()

    if not stop.is_set():
        raise RuntimeError("the HTTP server stopped without being asked to")


class BackgroundHttpServer:
    """The HTTP API served in a task, beside whatever else the loop is doing.

    ``serve`` below awaits uvicorn itself and is what the server process
    runs. This is for a program that starts the API as one component among
    several on a loop it owns, as the component manager does. The process's
    signal handlers are left alone here too.
    """

    def __init__(self, app: FastAPI, host: str, port: int) -> None:
        self._socket = _bind_http(host, port)
        # Port 0 asks the operating system for a free port; this is the one it gave.
        self.host, self.port = self._socket.getsockname()[:2]
        self._server = _Server(
            uvicorn.Config(app, host=self.host, port=self.port, log_config=None)
        )
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Serve, and return once uvicorn answers requests."""
        self._task = asyncio.create_task(self._server.serve(sockets=[self._socket]))
        while not self._server.started:
            if self._task.done():
                self._socket.close()
                self._task.result()
                raise StartupError("the HTTP server stopped while it was starting")
            await asyncio.sleep(0.01)

    async def stop(self) -> None:
        """Let requests in flight finish, then stop serving."""
        if self._task is None:
            return
        self._server.should_exit = True
        try:
            await self._task
        finally:
            self._socket.close()


async def _close_handler_clients(registry: RegistryManager) -> None:
    """Close the clients the registry holds for its handlers.

    Jobs are not dispatched through these clients: each request has a socket
    of its own on the event loop, which ``JobExecutor.close`` closes. These
    are the blocking clients the registry hands to anything else. A ZeroMQ
    socket closed under a thread that is using it aborts the process, so the
    loop's worker threads are joined first. The clients are then closed here
    and not by ``registry.close_all_clients``, which closes them in the pool
    that has just been shut down.
    """
    await asyncio.get_running_loop().shutdown_default_executor()
    with registry.lock:
        clients = [info["client"] for info in registry.registry.values() if info.get("client")]
        for info in registry.registry.values():
            info["client"] = None
    for client in clients:
        logger.info(f"Closing client for {client.address}", method="_close_handler_clients")
        client.terminate()


async def serve(deployment: DeploymentConfig, stop: asyncio.Event) -> None:
    """Run every component of the server until ``stop`` is set.

    On its way out it shuts down the loop's default executor, so it is the
    last thing its event loop does.

    Raises:
        StartupError: a port is taken or the data store cannot be created.
            Nothing is left running.
    """
    config = load_config()

    registry = RegistryManager()
    registry.load()

    try:
        dispatch = DispatchSettings.from_config(config)
    except ValueError as exc:
        raise StartupError(f"the dispatch settings are not usable: {exc}") from exc
    logger.info(
        "Dispatch settings",
        method="serve",
        max_running_jobs=dispatch.max_running_jobs,
        delivery_timeout=dispatch.delivery_timeout,
        max_job_duration=dispatch.max_job_duration,
    )

    execution_log = JobExecutionLog(max_size=1000)
    job_executor = JobExecutor(registry, execution_log=execution_log, settings=dispatch)

    db_url = os.environ.get("SCHEDULEZERO_DATABASE_URL", deployment.database_url)
    logger.info(f"Using database: {db_url}", method="serve")
    try:
        data_store = SQLAlchemyDataStore(db_url)
    except Exception as exc:
        raise StartupError(f"cannot create the data store: {exc}") from exc
    scheduler = AsyncScheduler(
        data_store=data_store,
        # A coroutine function is awaited on the loop; a synchronous one
        # scheduled directly runs in a worker thread, never on the loop.
        job_executors={"default": LoopSafeJobExecutor()},
    )

    registration_server = ZMQRegistrationServer(
        address=deployment.zmq_address,
        registry=registry.registry,
        registry_lock=registry.lock,
        registry_path=registry.registry_path,
        save_registry_callback=registry.save,
        # Handlers report the end of a job on this socket.
        completion_receiver=job_executor.receive_completion,
    )

    # Both ports are taken before the scheduler is started, so that a second
    # instance on the same ports stops before it runs anyone's schedules.
    http_socket = _bind_http(deployment.http_host, deployment.http_port)
    try:
        await _start_registration_server(registration_server)

        async with scheduler:
            # Every schedule runs this one task, and APScheduler runs one job
            # of a task at a time unless told otherwise.
            await scheduler.configure_task(
                JOB_EXECUTOR_TASK_ID,
                func=job_executor,
                max_running_jobs=dispatch.max_running_jobs,
            )
            await scheduler.start_in_background()
            logger.info("APScheduler started with persistent data store", method="serve")

            app = create_app(
                scheduler=scheduler,
                registry=registry,
                job_executor=job_executor,
                execution_log=execution_log,
                config=config,
                frontend_dir=deployment.frontend_dir,
            )
            server = _Server(
                uvicorn.Config(
                    app,
                    host=deployment.http_host,
                    port=deployment.http_port,
                    # Log through the handlers setup_logging installed.
                    log_config=None,
                )
            )
            logger.info(
                "HTTP server ready",
                method="serve",
                address=deployment.http_host,
                port=deployment.http_port,
            )
            await _serve_http(server, http_socket, stop)
        logger.info("APScheduler stopped", method="serve")
    finally:
        http_socket.close()
        await registration_server.stop()
        job_executor.close()
        await _close_handler_clients(registry)


async def _run(deployment: DeploymentConfig) -> None:
    stop = asyncio.Event()
    with _stop_on_signals(stop):
        await serve(deployment, stop)


def main() -> int:
    """Run the server. Returns the process's exit code."""
    deployment = get_deployment_config()
    setup_logging(
        level=deployment.log_level,
        log_file=deployment.log_file,
        format_style="detailed",
    )
    print_deployment_info(deployment)
    logger.info("Starting ScheduleZero server", method="main")

    try:
        asyncio.run(_run(deployment))
    except StartupError as exc:
        logger.critical(f"Start failed: {exc}", method="main")
        return 1
    except Exception:
        logger.critical("Server failed", method="main", exc_info=True)
        return 1

    logger.info("Server stopped", method="main")
    return 0


if __name__ == "__main__":
    sys.exit(main())
