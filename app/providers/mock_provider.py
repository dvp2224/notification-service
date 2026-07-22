import asyncio
import random

from app.providers.base import NotificationProvider, ProviderError


class MockProvider(NotificationProvider):
    """Simulates an external channel provider (email/SMS/push).

    Actual third-party integration is out of scope for this assignment;
    this simulates network latency and a configurable random failure rate
    so retry and circuit-breaker behavior can be exercised end to end.
    """

    def __init__(self, channel: str, failure_rate: float = 0.1, latency_seconds: float = 0.02):
        self.channel = channel
        self.failure_rate = failure_rate
        self.latency_seconds = latency_seconds

    async def send(self, user_id: str, subject: str | None, body: str) -> None:
        await asyncio.sleep(self.latency_seconds)
        if random.random() < self.failure_rate:
            raise ProviderError(f"{self.channel} provider failed to deliver to user {user_id}")
