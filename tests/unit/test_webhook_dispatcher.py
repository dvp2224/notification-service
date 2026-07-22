import hashlib
import hmac
import json

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Notification, NotificationRequest
from app.repositories import webhook_repository as webhook_repo
from app.services.webhook_dispatcher import WebhookDispatcher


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


async def _make_notification(db, user_id="u1", channel="email", status="sent"):
    request = NotificationRequest(user_id=user_id)
    db.add(request)
    await db.flush()
    notification = Notification(
        request_id=request.id,
        user_id=user_id,
        channel=channel,
        priority="normal",
        status=status,
        rendered_body="hi",
        template_vars={},
        max_retries=3,
    )
    db.add(notification)
    await db.flush()
    await db.commit()
    return notification


@pytest.mark.asyncio
async def test_dispatch_sends_signed_request_to_matching_subscription(db_session):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dispatcher = WebhookDispatcher(http_client=client, background_tasks=set())

    await webhook_repo.create_webhook(
        db_session, user_id="u1", url="http://example.test/hook", secret="s3cr3t", events=["notification.sent"]
    )
    notification = await _make_notification(db_session)

    await dispatcher.dispatch(db_session, "notification.sent", notification)
    for task in list(dispatcher.background_tasks):
        await task

    assert len(captured) == 1
    request = captured[0]
    body = request.content
    expected_signature = hmac.new(b"s3cr3t", body, hashlib.sha256).hexdigest()
    assert request.headers["X-Webhook-Signature"] == expected_signature
    payload = json.loads(body)
    assert payload["event"] == "notification.sent"
    assert payload["notification_id"] == notification.id

    await client.aclose()


@pytest.mark.asyncio
async def test_dispatch_skips_non_matching_event(db_session):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dispatcher = WebhookDispatcher(http_client=client, background_tasks=set())

    await webhook_repo.create_webhook(
        db_session, user_id="u1", url="http://example.test/hook", secret="s3cr3t", events=["notification.failed"]
    )
    notification = await _make_notification(db_session)

    await dispatcher.dispatch(db_session, "notification.sent", notification)
    for task in list(dispatcher.background_tasks):
        await task

    assert captured == []
    await client.aclose()


@pytest.mark.asyncio
async def test_dispatch_fires_for_global_subscription(db_session):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dispatcher = WebhookDispatcher(http_client=client, background_tasks=set())

    await webhook_repo.create_webhook(
        db_session, user_id=None, url="http://example.test/global", secret="s3cr3t", events=["notification.sent"]
    )
    notification = await _make_notification(db_session, user_id="any-user")

    await dispatcher.dispatch(db_session, "notification.sent", notification)
    for task in list(dispatcher.background_tasks):
        await task

    assert len(captured) == 1
    await client.aclose()


@pytest.mark.asyncio
async def test_dispatch_swallows_delivery_errors(db_session):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    dispatcher = WebhookDispatcher(http_client=client, background_tasks=set())

    await webhook_repo.create_webhook(
        db_session, user_id="u1", url="http://example.test/hook", secret="s3cr3t", events=["notification.sent"]
    )
    notification = await _make_notification(db_session)

    await dispatcher.dispatch(db_session, "notification.sent", notification)
    for task in list(dispatcher.background_tasks):
        await task  # should not raise, failure is logged and swallowed

    await client.aclose()
