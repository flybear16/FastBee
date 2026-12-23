"""com.fastbee.framework.manager.AsyncManager (springboot/fastbee-framework/src/main/java/com/fastbee/framework/manager/AsyncManager.java).

The tasks of a request (a login log row, an operation log row) run 10 ms later on
scheduledExecutorService, a pool of 50 threads, so the response does not wait for them.
"""

from __future__ import annotations

import concurrent.futures
import logging
import threading
from collections.abc import Callable

log = logging.getLogger("fastbee.async")


class _ScheduledExecutorService:
    """Spring's scheduledExecutorService bean, as far as AsyncManager uses it."""

    def __init__(self, pool_size: int = 50) -> None:
        self._pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=pool_size, thread_name_prefix="scheduled-"
        )

    def schedule(self, task: Callable[[], None], delay_ms: int) -> None:
        def submit() -> None:
            try:
                self._pool.submit(task).add_done_callback(_log_failure)
            except RuntimeError:  # the pool is shut down
                pass

        timer = threading.Timer(delay_ms / 1000, submit)
        timer.daemon = True
        timer.start()

    def shutdownAndAwaitTermination(self) -> None:
        self._pool.shutdown(wait=True)


def _log_failure(future: concurrent.futures.Future) -> None:
    error = future.exception()
    if error is not None:
        log.error("a scheduled task failed: %r", error, exc_info=error)


class AsyncManager:
    OPERATE_DELAY_TIME = 10  # milliseconds

    def __init__(self) -> None:
        self.executor = _ScheduledExecutorService()

    def execute(self, task: Callable[[], None]) -> None:
        self.executor.schedule(task, self.OPERATE_DELAY_TIME)

    def shutdown(self) -> None:
        self.executor.shutdownAndAwaitTermination()


_me = AsyncManager()


def me() -> AsyncManager:
    return _me
