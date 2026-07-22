import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api import analytics, notifications, preferences, webhooks
from app.config import get_settings
from app.database import AsyncSessionLocal, init_models
from app.logging_config import configure_logging
from app.models import Template
from app.providers import MockProvider
from app.queue.priority_queue import NotificationQueue
from app.queue.worker import NotificationWorker
from app.repositories import notification_repository as notif_repo
from app.services.circuit_breaker import CircuitBreaker
from app.services.notification_service import NotificationService
from app.services.rate_limiter import SlidingWindowRateLimiter
from app.services.webhook_dispatcher import WebhookDispatcher

logger = logging.getLogger(__name__)

SEED_TEMPLATES = [
    {
        "name": "welcome",
        "channel": None,
        "subject_template": "Welcome, {{name}}!",
        "body_template": "Hello {{name}}, welcome aboard!",
    },
    {
        "name": "order_shipped",
        "channel": None,
        "subject_template": "Your order {{order_id}} has shipped",
        "body_template": "Hello {{name}}, your order {{order_id}} has shipped and is on its way.",
    },
]


async def _seed_templates() -> None:
    async with AsyncSessionLocal() as db:
        for seed in SEED_TEMPLATES:
            existing = await db.get(Template, seed["name"])
            if not existing:
                db.add(Template(**seed))
        await db.commit()


def _make_service(app: FastAPI, db) -> NotificationService:
    state = app.state
    return NotificationService(
        db=db,
        queue=state.queue,
        rate_limiter=state.rate_limiter,
        circuit_breaker=state.circuit_breaker,
        providers=state.providers,
        max_retries=state.settings.max_retries,
        retry_base_delay_seconds=state.settings.retry_base_delay_seconds,
        background_tasks=state.background_tasks,
        webhook_dispatcher=state.webhook_dispatcher,
    )


class _ServiceScope:
    """Async context manager giving worker tasks a NotificationService bound
    to a fresh, short-lived DB session (workers run outside request scope)."""

    def __init__(self, app: FastAPI):
        self._app = app
        self._db = None

    async def __aenter__(self) -> NotificationService:
        self._db = AsyncSessionLocal()
        return _make_service(self._app, self._db)

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self._db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)

    await init_models()
    await _seed_templates()

    app.state.settings = settings
    app.state.queue = NotificationQueue()
    app.state.rate_limiter = SlidingWindowRateLimiter(max_events=settings.rate_limit_per_hour)
    app.state.circuit_breaker = CircuitBreaker(
        failure_threshold=settings.circuit_breaker_failure_threshold,
        recovery_seconds=settings.circuit_breaker_recovery_seconds,
    )
    app.state.providers = {
        "email": MockProvider("email", failure_rate=settings.provider_failure_rate),
        "sms": MockProvider("sms", failure_rate=settings.provider_failure_rate),
        "push": MockProvider("push", failure_rate=settings.provider_failure_rate),
    }
    app.state.background_tasks = set()
    app.state.http_client = httpx.AsyncClient()
    app.state.webhook_dispatcher = WebhookDispatcher(
        http_client=app.state.http_client,
        background_tasks=app.state.background_tasks,
        timeout_seconds=settings.webhook_timeout_seconds,
    )

    worker = NotificationWorker(
        app.state.queue, lambda: _ServiceScope(app), concurrency=settings.worker_concurrency
    )

    # Crash recovery: anything left `pending` from a previous run gets re-enqueued.
    async with AsyncSessionLocal() as db:
        pending = await notif_repo.get_pending_notifications(db)
        for notification in pending:
            await app.state.queue.put(notification.id, notification.priority)
        if pending:
            logger.info("requeued_pending_notifications", extra={"count": len(pending)})

    worker.start()
    app.state.worker = worker

    logger.info("app_started")
    yield

    await worker.stop()
    await app.state.http_client.aclose()
    logger.info("app_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Notification Service",
        description=(
            "Multi-channel (email/SMS/push) notification delivery service with "
            "priority queueing, retries with exponential backoff, rate limiting, "
            "and idempotency."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.include_router(notifications.router)
    app.include_router(preferences.router)
    app.include_router(analytics.router)
    app.include_router(webhooks.router)

    @app.get("/health", tags=["health"])
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
