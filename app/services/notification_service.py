import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification, NotificationRequest, NotificationStatus
from app.providers.base import NotificationProvider, ProviderError
from app.queue.priority_queue import NotificationQueue
from app.repositories import notification_repository as notif_repo
from app.repositories import preference_repository as pref_repo
from app.repositories import template_repository as tmpl_repo
from app.schemas.notification import NotificationCreate
from app.services.circuit_breaker import CircuitBreaker, CircuitOpenError
from app.services.rate_limiter import RateLimitExceeded, SlidingWindowRateLimiter
from app.services.template_service import render
from app.services.webhook_dispatcher import WebhookDispatcher

logger = logging.getLogger(__name__)

ALL_CHANNELS = ["email", "sms", "push"]


class TemplateNotFoundError(Exception):
    pass


class NotificationService:
    def __init__(
        self,
        db: AsyncSession,
        queue: NotificationQueue,
        rate_limiter: SlidingWindowRateLimiter,
        circuit_breaker: CircuitBreaker,
        providers: dict[str, NotificationProvider],
        max_retries: int,
        retry_base_delay_seconds: float,
        background_tasks: set,
        webhook_dispatcher: WebhookDispatcher | None = None,
    ):
        self.db = db
        self.queue = queue
        self.rate_limiter = rate_limiter
        self.circuit_breaker = circuit_breaker
        self.providers = providers
        self.max_retries = max_retries
        self.retry_base_delay_seconds = retry_base_delay_seconds
        self.background_tasks = background_tasks
        self.webhook_dispatcher = webhook_dispatcher

    async def _dispatch_webhook(self, event_type: str, notification: Notification) -> None:
        if self.webhook_dispatcher is not None:
            await self.webhook_dispatcher.dispatch(self.db, event_type, notification)

    async def create_request(
        self, payload: NotificationCreate
    ) -> tuple[NotificationRequest, list[Notification], bool]:
        if payload.idempotency_key:
            existing = await notif_repo.get_request_by_idempotency_key(
                self.db, payload.user_id, payload.idempotency_key
            )
            if existing:
                notifications = await notif_repo.get_notifications_for_request(self.db, existing.id)
                return existing, notifications, True

        subject, body = await self._resolve_content(payload)

        requested_channels = (
            [c.value for c in payload.channels] if payload.channels else await self._default_channels(payload.user_id)
        )
        allowed, skipped = await self._split_by_preference(payload.user_id, requested_channels)

        if allowed:
            try:
                await self.rate_limiter.check_and_consume(payload.user_id, len(allowed))
            except RateLimitExceeded as exc:
                logger.warning(
                    "rate_limit_exceeded",
                    extra={"user_id": payload.user_id, "retry_after": exc.retry_after_seconds},
                )
                raise

        request = NotificationRequest(
            user_id=payload.user_id,
            idempotency_key=payload.idempotency_key,
            template_name=payload.template_name,
        )
        self.db.add(request)
        await self.db.flush()

        notifications: list[Notification] = []
        for channel in allowed + skipped:
            status = NotificationStatus.pending.value if channel in allowed else NotificationStatus.skipped.value
            notification = Notification(
                request_id=request.id,
                user_id=payload.user_id,
                channel=channel,
                priority=payload.priority.value,
                status=status,
                subject=subject,
                rendered_body=body,
                template_vars=payload.template_vars,
                max_retries=self.max_retries,
                last_error=None if status == NotificationStatus.pending.value else "User has opted out of this channel",
            )
            self.db.add(notification)
            notifications.append(notification)

        await self.db.flush()
        await self.db.commit()

        for notification in notifications:
            if notification.status == NotificationStatus.pending.value:
                await self.queue.put(notification.id, notification.priority)
            else:
                await self._dispatch_webhook("notification.skipped", notification)

        logger.info(
            "notification_request_created",
            extra={
                "request_id": request.id,
                "user_id": payload.user_id,
                "channels": requested_channels,
                "skipped_channels": skipped,
            },
        )
        return request, notifications, False

    async def _resolve_content(self, payload: NotificationCreate) -> tuple[str | None, str]:
        if payload.template_name:
            template = await tmpl_repo.get_template(self.db, payload.template_name)
            if not template:
                raise TemplateNotFoundError(f"Template '{payload.template_name}' not found")
            subject = (
                render(template.subject_template, payload.template_vars) if template.subject_template else payload.subject
            )
            body = render(template.body_template, payload.template_vars)
            return subject, body

        subject = render(payload.subject, payload.template_vars) if payload.subject else None
        body = render(payload.body, payload.template_vars)
        return subject, body

    async def _default_channels(self, user_id: str) -> list[str]:
        prefs = await pref_repo.get_preferences(self.db, user_id)
        opted_out = {p.channel for p in prefs if not p.opted_in}
        return [c for c in ALL_CHANNELS if c not in opted_out]

    async def _split_by_preference(self, user_id: str, channels: list[str]) -> tuple[list[str], list[str]]:
        prefs = {p.channel: p.opted_in for p in await pref_repo.get_preferences(self.db, user_id)}
        allowed, skipped = [], []
        for channel in channels:
            if prefs.get(channel, True):
                allowed.append(channel)
            else:
                skipped.append(channel)
        return allowed, skipped

    async def get_notification(self, notification_id: str) -> Notification | None:
        return await notif_repo.get_notification(self.db, notification_id)

    async def list_user_notifications(
        self, user_id: str, channel: str | None = None, status: str | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[Notification], int]:
        return await notif_repo.list_user_notifications(self.db, user_id, channel, status, limit, offset)

    async def process_notification(self, notification_id: str) -> None:
        notification = await notif_repo.get_notification(self.db, notification_id)
        if notification is None or notification.status != NotificationStatus.pending.value:
            return

        provider = self.providers.get(notification.channel)
        if provider is None:
            notification.status = NotificationStatus.failed.value
            notification.last_error = f"No provider configured for channel '{notification.channel}'"
            await self.db.commit()
            return

        notification.attempts += 1
        attempt_number = notification.attempts

        try:
            self.circuit_breaker.before_call(notification.channel)
            await provider.send(notification.user_id, notification.subject, notification.rendered_body)
        except (ProviderError, CircuitOpenError) as exc:
            self.circuit_breaker.record_failure(notification.channel)
            notification.last_error = str(exc)
            notification.attempts_log = [
                *notification.attempts_log,
                {
                    "attempt": attempt_number,
                    "status": "failed",
                    "error": str(exc),
                    "at": datetime.now(timezone.utc).isoformat(),
                },
            ]

            if notification.attempts >= notification.max_retries:
                notification.status = NotificationStatus.failed.value
                logger.warning(
                    "notification_failed_permanently",
                    extra={
                        "notification_id": notification.id,
                        "channel": notification.channel,
                        "attempts": notification.attempts,
                    },
                )
            else:
                delay = self.retry_base_delay_seconds * (2 ** (attempt_number - 1))
                logger.info(
                    "notification_retry_scheduled",
                    extra={"notification_id": notification.id, "attempt": attempt_number, "delay_seconds": delay},
                )
                task = asyncio.create_task(
                    self._schedule_retry(notification.id, notification.priority, delay)
                )
                self.background_tasks.add(task)
                task.add_done_callback(self.background_tasks.discard)
            await self.db.commit()
            if notification.status == NotificationStatus.failed.value:
                await self._dispatch_webhook("notification.failed", notification)
            return

        self.circuit_breaker.record_success(notification.channel)
        notification.status = NotificationStatus.sent.value
        notification.sent_at = datetime.now(timezone.utc)
        notification.attempts_log = [
            *notification.attempts_log,
            {"attempt": attempt_number, "status": "sent", "error": None, "at": notification.sent_at.isoformat()},
        ]
        await self.db.commit()
        await self._dispatch_webhook("notification.sent", notification)

        # Simulate an async delivery confirmation from the provider.
        await asyncio.sleep(0.02)
        notification.status = NotificationStatus.delivered.value
        notification.delivered_at = datetime.now(timezone.utc)
        await self.db.commit()
        await self._dispatch_webhook("notification.delivered", notification)

        logger.info(
            "notification_delivered",
            extra={"notification_id": notification.id, "channel": notification.channel},
        )

    async def _schedule_retry(self, notification_id: str, priority: str, delay: float) -> None:
        await asyncio.sleep(delay)
        await self.queue.put(notification_id, priority)
