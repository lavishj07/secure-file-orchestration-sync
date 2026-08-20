from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from server.logging_setup import get_logger

log = get_logger("application")


@dataclass
class Job:
    name: str
    fn: Callable[..., Awaitable[Any]]
    args: tuple[Any, ...] = ()


class WorkerPool:
    def __init__(self, concurrency: int = 2, queue_size: int = 64) -> None:
        self.queue: asyncio.Queue[Job | None] = asyncio.Queue(maxsize=queue_size)
        self.concurrency = concurrency
        self._tasks: list[asyncio.Task[None]] = []
        self.healthy = True

    async def start(self) -> None:
        self._tasks = [asyncio.create_task(self._worker(i)) for i in range(self.concurrency)]

    async def submit(self, job: Job) -> None:
        await self.queue.put(job)

    async def stop(self) -> None:
        for _ in self._tasks:
            await self.queue.put(None)
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _worker(self, index: int) -> None:
        while True:
            job = await self.queue.get()
            try:
                if job is None:
                    return
                await job.fn(*job.args)
            except Exception as exc:
                self.healthy = False
                log.error("worker_job_failed", worker=index, error=str(exc))
            finally:
                self.queue.task_done()
                self.healthy = True
