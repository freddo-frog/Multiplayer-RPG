import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

log = logging.getLogger(__name__)

Job = Callable[[], Awaitable[None]]


class Scheduler(Protocol):
    def run_after(self, delay_s: float, job: Job, *, key: str) -> None:
        """Run `job` once after `delay_s`. Scheduling the same `key` again replaces it."""

    def run_every(self, interval_s: float, job: Job, *, key: str) -> None:
        """Run `job` every `interval_s` until cancelled."""

    def cancel(self, key: str) -> None: ...

    async def shutdown(self) -> None: ...


class AsyncioScheduler:
    """In-process scheduler. Jobs are lost on restart: fine, because jobs are only nudges."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def run_after(self, delay_s: float, job: Job, *, key: str) -> None:
        async def runner() -> None:
            await asyncio.sleep(delay_s)
            await self._safe(job, key)

        self._replace(key, runner())

    def run_every(self, interval_s: float, job: Job, *, key: str) -> None:
        async def runner() -> None:
            while True:
                await asyncio.sleep(interval_s)
                await self._safe(job, key)

        self._replace(key, runner())

    def cancel(self, key: str) -> None:
        task = self._tasks.pop(key, None)
        if task is not None:
            task.cancel()

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _replace(self, key: str, coro: Awaitable[None]) -> None:
        self.cancel(key)
        task: asyncio.Task[None] = asyncio.ensure_future(coro)
        self._tasks[key] = task
        task.add_done_callback(
            lambda t: self._tasks.pop(key, None) if self._tasks.get(key) is t else None
        )

    @staticmethod
    async def _safe(job: Job, key: str) -> None:
        try:
            await job()
        except Exception:
            log.exception("job %s failed", key)
