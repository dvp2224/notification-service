import asyncio

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.enums import Priority
from app.providers.base import NotificationProvider, ProviderError
from app.queue.priority_queue import NotificationQueue
from app.repositories import preference_repository as pref_repo
from app.schemas.notification import NotificationCreate
from app.services.circuit_breaker import CircuitBreaker
from app.services.notification_service import NotificationService
from app.services.rate_limiter import SlidingWindowRateLimiter


class AlwaysFailProvider(NotificationProvider):
    channel = "email"

    async def send(self, user_id, subject, body):
        raise ProviderError("simulated failure")


class AlwaysSucceedProvider(NotificationProvider):
    channel = "email"

    async def send(self, user_id, subject, body):
        return None


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    await engine.dispose()


def make_service(db, provider, max_retries=3, retry_base_delay_seconds=0.01):
    return NotificationService(
        db=db,
        queue=NotificationQueue(),
        rate_limiter=SlidingWindowRateLimiter(max_events=100),
        circuit_breaker=CircuitBreaker(failure_threshold=10, recovery_seconds=60),
        providers={"email": provider},
        max_retries=max_retries,
        retry_base_delay_seconds=retry_base_delay_seconds,
        background_tasks=set(),
    )


@pytest.mark.asyncio
async def test_create_request_creates_pending_notification(db_session):
    service = make_service(db_session, AlwaysSucceedProvider())
    payload = NotificationCreate(user_id="u1", channels=["email"], body="hi", priority=Priority.normal)

    request, notifications, replayed = await service.create_request(payload)

    assert not replayed
    assert len(notifications) == 1
    assert notifications[0].status == "pending"
    assert notifications[0].request_id == request.id


@pytest.mark.asyncio
async def test_idempotent_replay_returns_same_notifications(db_session):
    service = make_service(db_session, AlwaysSucceedProvider())
    payload = NotificationCreate(user_id="u1", channels=["email"], body="hi", idempotency_key="key-1")

    _, first_notifications, first_replayed = await service.create_request(payload)
    _, second_notifications, second_replayed = await service.create_request(payload)

    assert not first_replayed
    assert second_replayed
    assert [n.id for n in first_notifications] == [n.id for n in second_notifications]


@pytest.mark.asyncio
async def test_process_notification_retries_then_fails(db_session):
    service = make_service(db_session, AlwaysFailProvider(), max_retries=3, retry_base_delay_seconds=0.01)
    payload = NotificationCreate(user_id="u1", channels=["email"], body="hi")
    _, notifications, _ = await service.create_request(payload)
    notification_id = notifications[0].id

    for _ in range(3):
        await service.process_notification(notification_id)

    updated = await service.get_notification(notification_id)
    assert updated.status == "failed"
    assert updated.attempts == 3
    assert len(updated.attempts_log) == 3
    assert all(entry["status"] == "failed" for entry in updated.attempts_log)

    await asyncio.sleep(0.1)  # let scheduled-retry background tasks settle


@pytest.mark.asyncio
async def test_process_notification_success_marks_delivered(db_session):
    service = make_service(db_session, AlwaysSucceedProvider())
    payload = NotificationCreate(user_id="u1", channels=["email"], body="hi")
    _, notifications, _ = await service.create_request(payload)
    notification_id = notifications[0].id

    await service.process_notification(notification_id)

    updated = await service.get_notification(notification_id)
    assert updated.status == "delivered"
    assert updated.sent_at is not None
    assert updated.delivered_at is not None
    assert updated.attempts == 1


@pytest.mark.asyncio
async def test_opted_out_channel_is_skipped(db_session):
    await pref_repo.upsert_preference(db_session, "u1", "email", False)
    await db_session.commit()

    service = make_service(db_session, AlwaysSucceedProvider())
    payload = NotificationCreate(user_id="u1", channels=["email"], body="hi")

    _, notifications, _ = await service.create_request(payload)

    assert notifications[0].status == "skipped"
    assert notifications[0].last_error == "User has opted out of this channel"


@pytest.mark.asyncio
async def test_missing_template_raises(db_session):
    from app.services.notification_service import TemplateNotFoundError

    service = make_service(db_session, AlwaysSucceedProvider())
    payload = NotificationCreate(user_id="u1", channels=["email"], template_name="does-not-exist")

    with pytest.raises(TemplateNotFoundError):
        await service.create_request(payload)
