import pytest


@pytest.mark.asyncio
async def test_create_and_get_notification(client):
    resp = await client.post(
        "/notifications",
        json={"user_id": "user-1", "channels": ["email"], "body": "Hello there", "priority": "high"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["idempotent_replay"] is False
    assert len(data["notifications"]) == 1
    notification_id = data["notifications"][0]["id"]

    get_resp = await client.get(f"/notifications/{notification_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == notification_id


@pytest.mark.asyncio
async def test_get_missing_notification_returns_404(client):
    resp = await client.get("/notifications/does-not-exist")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_requires_template_or_body(client):
    resp = await client.post("/notifications", json={"user_id": "user-1", "channels": ["email"]})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_idempotency_key_prevents_duplicate(client):
    body = {"user_id": "user-2", "channels": ["sms"], "body": "hi", "idempotency_key": "abc-123"}
    first = await client.post("/notifications", json=body)
    second = await client.post("/notifications", json=body)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["request_id"] == second.json()["request_id"]
    assert second.json()["idempotent_replay"] is True


@pytest.mark.asyncio
async def test_default_channels_used_when_omitted(client):
    resp = await client.post("/notifications", json={"user_id": "user-3", "body": "hi"})
    assert resp.status_code == 201
    channels = {n["channel"] for n in resp.json()["notifications"]}
    assert channels == {"email", "sms", "push"}


@pytest.mark.asyncio
async def test_opted_out_channel_is_marked_skipped(client):
    await client.post(
        "/users/user-4/preferences",
        json={"preferences": [{"channel": "email", "opted_in": False}]},
    )
    resp = await client.post(
        "/notifications", json={"user_id": "user-4", "channels": ["email", "sms"], "body": "hi"}
    )
    assert resp.status_code == 201
    by_channel = {n["channel"]: n["status"] for n in resp.json()["notifications"]}
    assert by_channel["email"] == "skipped"
    assert by_channel["sms"] == "pending"


@pytest.mark.asyncio
async def test_user_notification_history(client):
    await client.post("/notifications", json={"user_id": "user-5", "channels": ["push"], "body": "hi"})
    await client.post("/notifications", json={"user_id": "user-5", "channels": ["email"], "body": "hi2"})

    resp = await client.get("/users/user-5/notifications")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2


@pytest.mark.asyncio
async def test_notification_history_filters_by_channel(client):
    await client.post("/notifications", json={"user_id": "user-5b", "channels": ["push"], "body": "hi"})
    await client.post("/notifications", json={"user_id": "user-5b", "channels": ["email"], "body": "hi2"})

    resp = await client.get("/users/user-5b/notifications", params={"channel": "email"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["channel"] == "email"


@pytest.mark.asyncio
async def test_rate_limit_enforced(client):
    for _ in range(100):
        resp = await client.post(
            "/notifications", json={"user_id": "rate-user", "channels": ["push"], "body": "hi"}
        )
        assert resp.status_code == 201
    over_limit = await client.post(
        "/notifications", json={"user_id": "rate-user", "channels": ["push"], "body": "hi"}
    )
    assert over_limit.status_code == 429


@pytest.mark.asyncio
async def test_template_rendering(client):
    resp = await client.post(
        "/notifications",
        json={
            "user_id": "user-6",
            "channels": ["email"],
            "template_name": "welcome",
            "template_vars": {"name": "Ada"},
        },
    )
    assert resp.status_code == 201
    body = resp.json()["notifications"][0]["rendered_body"]
    assert "Ada" in body


@pytest.mark.asyncio
async def test_unknown_template_returns_404(client):
    resp = await client.post(
        "/notifications",
        json={
            "user_id": "user-7",
            "channels": ["email"],
            "template_name": "does-not-exist",
            "template_vars": {},
        },
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_batch_endpoint(client):
    resp = await client.post(
        "/notifications/batch",
        json={
            "notifications": [
                {"user_id": "batch-1", "channels": ["email"], "body": "hi"},
                {"user_id": "batch-2", "channels": ["sms"], "body": "hi"},
            ]
        },
    )
    assert resp.status_code == 201
    results = resp.json()["results"]
    assert len(results) == 2
    assert all(r["success"] for r in results)


@pytest.mark.asyncio
async def test_batch_endpoint_reports_partial_failure(client):
    resp = await client.post(
        "/notifications/batch",
        json={
            "notifications": [
                {"user_id": "batch-3", "channels": ["email"], "body": "hi"},
                {"user_id": "batch-4", "channels": ["email"], "template_name": "does-not-exist"},
            ]
        },
    )
    assert resp.status_code == 201
    results = resp.json()["results"]
    assert results[0]["success"] is True
    assert results[1]["success"] is False
    assert results[1]["error"] is not None
