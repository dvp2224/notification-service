import asyncio
import itertools

from app.models.enums import PRIORITY_RANK, Priority


class NotificationQueue:
    """In-memory priority queue for demo purposes.

    Notifications are ordered by priority (critical > high > normal > low)
    and FIFO within the same priority. The notifications table is the
    durable source of truth: any row still `pending` is re-enqueued on
    startup (see `main.lifespan`), so a process restart does not lose
    work. In a horizontally scaled deployment this would be replaced by a
    durable broker (SQS/RabbitMQ/Redis Streams) shared across worker
    processes/pods.
    """

    def __init__(self):
        self._queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._counter = itertools.count()

    async def put(self, notification_id: str, priority: str) -> None:
        rank = PRIORITY_RANK[Priority(priority)]
        await self._queue.put((rank, next(self._counter), notification_id))

    async def get(self) -> str:
        _, _, notification_id = await self._queue.get()
        return notification_id

    def task_done(self) -> None:
        self._queue.task_done()

    def qsize(self) -> int:
        return self._queue.qsize()
