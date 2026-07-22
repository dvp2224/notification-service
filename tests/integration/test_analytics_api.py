import pytest


@pytest.mark.asyncio
async def test_analytics_reflects_created_notifications(client):
    await client.post("/notifications", json={"user_id": "analytics-user", "channels": ["email"], "body": "hi"})
    resp = await client.get("/analytics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    assert any(item["channel"] == "email" for item in data["breakdown"])


@pytest.mark.asyncio
async def test_analytics_filters_by_channel(client):
    await client.post("/notifications", json={"user_id": "analytics-user-2", "channels": ["sms"], "body": "hi"})
    resp = await client.get("/analytics", params={"channel": "sms"})
    assert resp.status_code == 200
    assert all(item["channel"] == "sms" for item in resp.json()["breakdown"])
