"""
The handler list against a real handler: registered, up, and then down.

``test_web_api.py`` answers every ping from a stand-in. Here a real
``ZMQHandlerBase`` handler registers with a real registration server, and
``/api/handlers`` pings it through the route's own probe, which opens a socket
of its own for each ping. Everything runs in the test's process, on ports the
operating system hands out.
"""
import asyncio
import socket
import sys
from pathlib import Path

import httpx
from apscheduler import AsyncScheduler

from schedule_zero.handler_registry import RegistryManager
from schedule_zero.job_execution_log import JobExecutionLog
from schedule_zero.job_executor import JobExecutor
from schedule_zero.web.app import create_app
from schedule_zero.web.dependencies import JOB_EXECUTOR_TASK_ID
from schedule_zero.zmq_registration_server import ZMQRegistrationServer

sys.path.insert(0, str(Path(__file__).parent))
from async_dispatch_handler import TimedHandler  # noqa: E402


def free_tcp_address() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"tcp://127.0.0.1:{probe.getsockname()[1]}"


async def handlers(client):
    response = await client.get("/api/handlers")
    assert response.status_code == 200
    return {handler["id"]: handler for handler in response.json()["handlers"]}


async def test_a_registered_handler_reads_connected_then_disconnected_once_stopped(tmp_path):
    registry = RegistryManager(registry_path=str(tmp_path / "handler_registry.yaml"))
    execution_log = JobExecutionLog(max_size=10)
    job_executor = JobExecutor(registry, execution_log=execution_log)
    registration = ZMQRegistrationServer(
        address=free_tcp_address(),
        registry=registry.registry,
        registry_lock=registry.lock,
        registry_path=registry.registry_path,
        save_registry_callback=registry.save,
        completion_receiver=job_executor.receive_completion,
    )
    registration.start(asyncio.get_running_loop())
    handler = TimedHandler(
        handler_id="live",
        handler_address=free_tcp_address(),
        server_address=registration.address,
        registration_retry_interval=1,
    )
    try:
        async with asyncio.timeout(5):
            while not registration.running:
                await asyncio.sleep(0.01)
        await asyncio.to_thread(handler.start)
        async with asyncio.timeout(15):
            while not handler.is_registered:
                await asyncio.sleep(0.02)

        async with AsyncScheduler() as scheduler:
            await scheduler.configure_task(JOB_EXECUTOR_TASK_ID, func=job_executor)
            app = create_app(
                scheduler=scheduler,
                registry=registry,
                job_executor=job_executor,
                execution_log=execution_log,
            )
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://schedulezero.test") as client:
                up = (await handlers(client))["live"]
                await asyncio.to_thread(handler.stop)
                down = (await handlers(client))["live"]
    finally:
        await asyncio.to_thread(handler.stop)
        await registration.stop()
        job_executor.close()

    assert up["status"] == "Connected"
    assert up["address"] == handler.handler_address
    assert up["protocol"] == 2
    assert {"work", "echo", "fail", "ping"} <= set(up["methods"])
    assert up["runs_in_flight"] == 0

    # Still registered, and no longer answering.
    assert (down["status"], down["runs_in_flight"]) == ("Disconnected", 0)
