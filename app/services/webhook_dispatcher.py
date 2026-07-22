import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification, WebhookSubscription
from app.repositories import webhook_repository as webhook_repo

logger = logging.getLogger(__name__)


class WebhookDispatcher:
    """Fires delivery-status callbacks to client-registered webhook URLs.

    Dispatch is fire-and-forget from the caller's perspective: matching
    subscriptions are looked up synchronously (using the caller's DB
    session), but the actual HTTP delivery happens in a detached background
    task so a slow or unreachable client endpoint never blocks notification
    processing. Failures are logged, not retried — a production system would
    want the same retry/backoff and dead-lettering notifications themselves
    get (see DESIGN.md).
    """

    def __init__(self, http_client: httpx.AsyncClient, background_tasks: set, timeout_seconds: float = 5.0):
        self.http_client = http_client
        self.background_tasks = background_tasks
        self.timeout_seconds = timeout_seconds

    async def dispatch(self, db: AsyncSession, event_type: str, notification: Notification) -> None:
        subscriptions = await webhook_repo.get_active_subscriptions_for_user(db, notification.user_id)
        matching = [s for s in subscriptions if event_type in s.events]
        for subscription in matching:
            task = asyncio.create_task(self._send(subscription, event_type, notification))
            self.background_tasks.add(task)
            task.add_done_callback(self.background_tasks.discard)

    async def _send(self, subscription: WebhookSubscription, event_type: str, notification: Notification) -> None:
        payload = {
            "event": event_type,
            "notification_id": notification.id,
            "request_id": notification.request_id,
            "user_id": notification.user_id,
            "channel": notification.channel,
            "status": notification.status,
            "attempts": notification.attempts,
            "last_error": notification.last_error,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        body = json.dumps(payload, sort_keys=True).encode()
        signature = hmac.new(subscription.secret.encode(), body, hashlib.sha256).hexdigest()

        try:
            response = await self.http_client.post(
                subscription.url,
                content=body,
                headers={"Content-Type": "application/json", "X-Webhook-Signature": signature},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
        except Exception as exc:
            logger.warning(
                "webhook_delivery_failed",
                extra={"webhook_id": subscription.id, "url": subscription.url, "event": event_type, "error": str(exc)},
            )
