"""Async keyed worker queue and thread-pool CPU executor for concurrent bot operations."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Callable, Coroutine

from _utils import optional_import

_GLOBAL_QUEUE: "AsyncTaskQueue | None" = None


class AsyncTaskQueue:
    """Concurrent task queue with per-key FIFO ordering and thread-pool CPU offloading."""

    def __init__(self, max_workers: int = 8, cpu_workers: int = 4) -> None:
        self.max_workers = max(1, int(max_workers))
        self.cpu_workers = max(1, int(cpu_workers))
        self._executor: ThreadPoolExecutor | None = None
        self._bound_loop: asyncio.AbstractEventLoop | None = None
        self._semaphore: asyncio.Semaphore | None = None
        self._tails: dict[str, asyncio.Event] = {}
        self._pending_tasks: set[asyncio.Task] = set()

    def _get_executor(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self.cpu_workers,
                thread_name_prefix="higharch-cpu",
            )
        return self._executor

    def _ensure_loop_state(self) -> asyncio.AbstractEventLoop:
        loop = asyncio.get_running_loop()
        if self._bound_loop is not loop:
            self._bound_loop = loop
            self._semaphore = asyncio.Semaphore(self.max_workers)
            self._tails.clear()
            self._pending_tasks.clear()
        return loop

    async def enqueue_keyed(
        self,
        key: str,
        coro_factory: Callable[[], Coroutine[Any, Any, Any]],
    ) -> Any:
        """Execute coro_factory while serializing tasks sharing the same key."""
        self._ensure_loop_state()
        assert self._semaphore is not None

        prev_done = self._tails.get(key)
        cur_done = asyncio.Event()
        self._tails[key] = cur_done

        async def _runner() -> Any:
            try:
                if prev_done is not None:
                    await prev_done.wait()
                async with self._semaphore:
                    return await coro_factory()
            finally:
                cur_done.set()
                if self._tails.get(key) is cur_done:
                    self._tails.pop(key, None)

        task = asyncio.create_task(_runner())
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)
        return await task

    def enqueue_fire_and_forget(
        self,
        key: str,
        coro_factory: Callable[[], Coroutine[Any, Any, Any]],
        logger=None,
    ) -> asyncio.Task:
        """Schedule a keyed async job in the background with error logging."""
        self._ensure_loop_state()

        async def _wrapped() -> None:
            try:
                await self.enqueue_keyed(key, coro_factory)
            except Exception as exc:
                if logger:
                    logger.error(f"taskq: background job '{key}' failed: {exc}")

        task = asyncio.create_task(_wrapped())
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)
        return task

    async def run_cpu(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run a blocking CPU-bound function in the thread pool without blocking the event loop."""
        loop = self._ensure_loop_state()
        call = partial(fn, *args, **kwargs) if kwargs else partial(fn, *args)
        return await loop.run_in_executor(self._get_executor(), call)

    async def stop(self) -> None:
        """Await pending background tasks and shut down the thread pool."""
        tasks = list(self._pending_tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None


def get_queue() -> AsyncTaskQueue:
    """Return the process-wide AsyncTaskQueue singleton."""
    global _GLOBAL_QUEUE
    if _GLOBAL_QUEUE is None:
        _GLOBAL_QUEUE = AsyncTaskQueue()
    return _GLOBAL_QUEUE


async def enqueue_keyed(key: str, coro_factory: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
    return await get_queue().enqueue_keyed(key, coro_factory)


def enqueue_fire_and_forget(
    key: str,
    coro_factory: Callable[[], Coroutine[Any, Any, Any]],
    logger=None,
) -> asyncio.Task:
    return get_queue().enqueue_fire_and_forget(key, coro_factory, logger=logger)


async def run_cpu(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    return await get_queue().run_cpu(fn, *args, **kwargs)


def run(logger=None) -> None:
    """Entry point for async task queue plugin."""
    _ = optional_import("db")
    get_queue()
    log = logger.working if logger and hasattr(logger, "working") else print
    log("taskq: async worker queue & CPU executor ready")
