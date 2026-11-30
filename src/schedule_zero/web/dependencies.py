"""What the routers are given: the objects ``create_app`` was built with.

Every use of the scheduler, the registry, the executor and the execution log
by a route goes through one of these, so a test can replace any of them with
``app.dependency_overrides`` and no route reaches for a module global.
"""
from collections.abc import Callable
from typing import Annotated, Any

from apscheduler import AsyncScheduler
from fastapi import Depends, Request

from ..handler_registry import RegistryManager
from ..job_execution_log import JobExecutionLog
from ..job_executor import JobExecutor
from ..run_tracker import RunTracker
from ..zmq_client import ZMQClient

# The task the server registers with APScheduler; every schedule runs it.
JOB_EXECUTOR_TASK_ID = "job_executor"

# How long the handler list waits for one handler to answer a ping.
HANDLER_PROBE_TIMEOUT_MS = 2000

# How long the health check waits for the scheduler's data store to answer.
STORE_CHECK_TIMEOUT_S = 5.0


def get_scheduler(request: Request) -> AsyncScheduler:
    return request.app.state.scheduler


def get_registry(request: Request) -> RegistryManager:
    return request.app.state.registry


def get_job_executor(request: Request) -> JobExecutor:
    return request.app.state.job_executor


def get_execution_log(request: Request) -> JobExecutionLog:
    return request.app.state.execution_log


def get_run_tracker(request: Request) -> RunTracker:
    """The runs the executor is waiting on."""
    return request.app.state.job_executor.runs


def get_config(request: Request) -> dict[str, Any]:
    return request.app.state.config


def probe_handler(address: str) -> bool:
    """Say whether the handler at ``address`` answers a ping.

    Blocking, for up to the probe timeout. It opens a socket of its own and
    closes it again: the registry's client for a handler carries that
    handler's jobs, and a ZeroMQ socket must not be used from two threads.
    """
    client = ZMQClient(address, timeout=HANDLER_PROBE_TIMEOUT_MS)
    try:
        client.connect()
        client.ping()
        return True
    except Exception:
        return False
    finally:
        client.terminate()


def get_handler_probe() -> Callable[[str], bool]:
    return probe_handler


SchedulerDep = Annotated[AsyncScheduler, Depends(get_scheduler)]
RegistryDep = Annotated[RegistryManager, Depends(get_registry)]
JobExecutorDep = Annotated[JobExecutor, Depends(get_job_executor)]
ExecutionLogDep = Annotated[JobExecutionLog, Depends(get_execution_log)]
RunTrackerDep = Annotated[RunTracker, Depends(get_run_tracker)]
ConfigDep = Annotated[dict[str, Any], Depends(get_config)]
HandlerProbeDep = Annotated[Callable[[str], bool], Depends(get_handler_probe)]
