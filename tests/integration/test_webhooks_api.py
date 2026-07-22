import asyncio
import hashlib
import hmac
import json

import httpx
import pytest


@pytest.mark.asyncio
async def test_register_list_and_delete_webhook(client):
    create_resp = await client.post(
        "/webhooks",
        json={"user_id": "user-1", "url": "http://example.test/hook", "events": ["notification.sent"]},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["user_id"] == "user-1"
    assert "secret" in created and len(created["secret"]) > 0
    webhook_id = created["id"]

    list_resp = await client.get("/webhooks", params={"user_id": "user-1"})
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) == 1
    assert "secret" not in items[0]

    delete_resp = await client.delete(f"/webhooks/{webhook_id}")
    assert delete_resp.status_code == 204

    list_after = await client.get("/webhooks", params={"user_id": "user-1"})
    assert list_after.json()["items"] == []


@pytest.mark.asyncio
async def test_delete_missing_webhook_returns_404(client):
    resp = await client.delete("/webhooks/does-not-exist")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_register_webhook_rejects_unknown_event(client):
    resp = await client.post(
        "/webhooks",
        json={"user_id": "user-1", "url": "http://example.test/hook", "events": ["not.a.real.event"]},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_webhook_fires_on_delivery_lifecycle(app, client):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True})

    # Swap in a mock transport so no real network call is made; the
    # dispatcher itself (signing, matching, fire-and-forget scheduling) is
    # exercised for real through the live app.
    app.state.webhook_dispatcher.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    register_resp = await client.post(
        "/webhooks",
        json={
            "user_id": "webhook-user",
            "url": "http://example.test/hook",
            "events": ["notification.sent", "notification.delivered"],
        },
    )
    secret = register_resp.json()["secret"]

    create_resp = await client.post(
        "/notifications",
        json={"user_id": "webhook-user", "channels": ["email"], "body": "hi"},
    )
    assert create_resp.status_code == 201

    for _ in range(20):
        if len(captured) >= 2:
            break
        await asyncio.sleep(0.05)

    assert len(captured) == 2
    events = {json.loads(r.content)["event"] for r in captured}
    assert events == {"notification.sent", "notification.delivered"}

    for request in captured:
        expected_signature = hmac.new(secret.encode(), request.content, hashlib.sha256).hexdigest()
        assert request.headers["X-Webhook-Signature"] == expected_signature


@pytest.mark.asyncio
async def test_webhook_fires_on_skip(app, client):
    captured = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    app.state.webhook_dispatcher.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    await client.post(
        "/webhooks",
        json={"user_id": "skip-user", "url": "http://example.test/hook", "events": ["notification.skipped"]},
    )
    await client.post(
        "/users/skip-user/preferences",
        json={"preferences": [{"channel": "email", "opted_in": False}]},
    )

    resp = await client.post(
        "/notifications", json={"user_id": "skip-user", "channels": ["email"], "body": "hi"}
    )
    assert resp.status_code == 201

    for _ in range(20):
        if captured:
            break
        await asyncio.sleep(0.05)

    assert len(captured) == 1
    assert json.loads(captured[0].content)["event"] == "notification.skipped"
