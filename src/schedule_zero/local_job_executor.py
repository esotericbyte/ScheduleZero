"""An APScheduler job executor that never runs blocking code on the event loop.

APScheduler 4.0.0a6 gives every task the first job executor the scheduler
has, which is the one that calls the task's function on the event loop
thread. A synchronous function scheduled directly, with ``add_schedule`` or
``configure_task``, then blocks the loop for as long as it runs, and no other
job starts meanwhile. Upstream's answer is to name the ``threadpool``
executor for each such task by hand.

``LoopSafeJobExecutor`` chooses by the function instead, and does the running
with upstream's own two executors: a coroutine function goes to
``AsyncJobExecutor`` and is awaited on the loop, and anything else goes to
``ThreadPoolJobExecutor`` and runs in a worker thread.
"""
import inspect
from collections.abc import Callable
from contextlib import AsyncExitStack
from typing import Any

from apscheduler import Job
from apscheduler.abc import JobExecutor
from apscheduler.executors.async_ import AsyncJobExecutor
from apscheduler.executors.thread import ThreadPoolJobExecutor

# Upstream's own default for its thread pool.
DEFAULT_MAX_WORKERS = 40


def runs_on_the_loop(func: Callable[..., Any]) -> bool:
    """Say whether calling ``func`` gives a coroutine and blocks nothing itself.

    True for a coroutine function, a bound method or ``functools.partial`` of
    one, and an object whose ``__call__`` is one.
    """
    return inspect.iscoroutinefunction(func) or inspect.iscoroutinefunction(
        getattr(func, "__call__", None)
    )


class LoopSafeJobExecutor(JobExecutor):
    """Awaits coroutine functions on the loop and runs every other callable in a thread."""

    def __init__(self, max_workers: int = DEFAULT_MAX_WORKERS) -> None:
        self._on_the_loop = AsyncJobExecutor()
        self._in_threads = ThreadPoolJobExecutor(max_workers=max_workers)

    async def start(self, exit_stack: AsyncExitStack) -> None:
        await self._on_the_loop.start(exit_stack)
        await self._in_threads.start(exit_stack)

    async def run_job(self, func: Callable[..., Any], job: Job) -> Any:
        if runs_on_the_loop(func):
            return await self._on_the_loop.run_job(func, job)

        retval = await self._in_threads.run_job(func, job)
        if inspect.isawaitable(retval):
            # A synchronous wrapper around a coroutine function: its own part
            # ran in the thread, and what it returned is awaited here.
            retval = await retval
        return retval
