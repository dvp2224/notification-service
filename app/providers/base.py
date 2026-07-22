from abc import ABC, abstractmethod


class ProviderError(Exception):
    pass


class NotificationProvider(ABC):
    channel: str

    @abstractmethod
    async def send(self, user_id: str, subject: str | None, body: str) -> None:
        """Send the notification. Raise ProviderError on failure."""
