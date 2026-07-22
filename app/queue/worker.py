import asyncio
import logging
from collections.abc import Callable

from app.queue.priority_queue import NotificationQueue

logger = logging.getLogger(__name__)


class NotificationWorker:
    """Pool of asyncio consumers draining the priority queue.

    `service_factory` must be a zero-arg callable returning an async context
    manager that yields a NotificationService bound to its own DB session
    (see `main._ServiceScope`), so each processed notification gets an
    isolated session even though workers run outside of a request.
    """

    def __init__(self, queue: NotificationQueue, service_factory: Callable, concurrency: int = 4):
        self._queue = queue
        self._service_factory = service_factory
        self._concurrency = concurrency
        self._tasks: list[asyncio.Task] = []
        self._stopping = False

    def start(self) -> None:
        self._tasks = [asyncio.create_task(self._run(i)) for i in range(self._concurrency)]

    async def stop(self) -> None:
        self._stopping = True
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _run(self, worker_index: int) -> None:
        while not self._stopping:
            try:
                notification_id = await self._queue.get()
            except asyncio.CancelledError:
                break
            try:
                async with self._service_factory() as service:
                    await service.process_notification(notification_id)
            except Exception:
                logger.exception(
                    "worker_processing_failed",
                    extra={"worker_index": worker_index, "notification_id": notification_id},
                )
            finally:
                self._queue.task_done()
