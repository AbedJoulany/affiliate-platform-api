import asyncio
from collections.abc import Coroutine

_async_runner: asyncio.Runner | None = None


def _get_async_runner() -> asyncio.Runner:
    global _async_runner
    if _async_runner is None:
        _async_runner = asyncio.Runner()
    return _async_runner


def close_async_runner() -> None:
    """Dispose worker async resources, then close the worker event loop."""

    global _async_runner
    if _async_runner is not None:
        async def _cleanup() -> None:
            from app.core.database import dispose_async_engine
            from app.services.automation_execution_gate import dispose_runtime_redis

            await dispose_async_engine()
            await dispose_runtime_redis()

        _async_runner.run(_cleanup())
        _async_runner.close()
        _async_runner = None


def run_async[T](coro: Coroutine[object, object, T]) -> T:
    """Run an async coroutine from a sync Celery task.

    Reuse one event loop for the lifetime of a worker process so async database
    connections and Redis clients are never reused across closed loops. Shared
    resources are disposed by the Celery worker-process shutdown hook after the
    worker has stopped accepting tasks.
    """
    return _get_async_runner().run(coro)
