"""Bound expensive route work and share retries without caching completed missions."""
import asyncio
from collections.abc import Awaitable, Callable, Hashable
import threading
from typing import Any


class RouteBusy(RuntimeError):
    """A different route is already using the available calculation capacity."""

    def __init__(self):
        super().__init__('Another route is being calculated. Please wait for it to finish and try again.')


class RouteRequests:
    """Share in-flight work on one loop and cap active work across all loops.

    A cancelled HTTP waiter must not cancel the calculation or its persistence.
    Completed results are deliberately not cached: a later request starts a new
    mission with its own actual departure/forecast evaluation time.
    """

    def __init__(self, max_active=1):
        if max_active < 1:
            raise ValueError('Route calculation capacity must be at least one.')
        self._slots = threading.BoundedSemaphore(max_active)
        self._lock = threading.Lock()
        self._inflight = {}

    async def run(self, key: Hashable, compute: Callable[[], Awaitable[Any]]):
        loop = asyncio.get_running_loop()
        identity = (loop, key)
        with self._lock:
            task = self._inflight.get(identity)
            if task is None:
                if not self._slots.acquire(blocking=False):
                    raise RouteBusy()
                try:
                    task = loop.create_task(self._compute(identity, compute))
                except BaseException:
                    self._slots.release()
                    raise
                self._inflight[identity] = task
                task.add_done_callback(lambda completed: self._finished(identity, completed))
        return await asyncio.shield(task)

    async def _compute(self, identity, compute):
        # Register the task before work can finish, even with an eager task
        # factory. No calculation is started while holding the registry lock.
        await asyncio.sleep(0)
        return await compute()

    def _finished(self, identity, task):
        # A done callback also covers cancellation before the coroutine starts,
        # when a finally block inside that coroutine would never execute.
        with self._lock:
            if self._inflight.get(identity) is task:
                self._inflight.pop(identity, None)
                self._slots.release()
        # A browser may disconnect before a failed calculation finishes. Retrieve
        # the exception to avoid an orphan warning; active waiters still receive it.
        if not task.cancelled():
            task.exception()
