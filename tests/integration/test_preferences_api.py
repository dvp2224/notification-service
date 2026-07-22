import pytest


@pytest.mark.asyncio
async def test_get_preferences_defaults_to_opted_in(client):
    resp = await client.get("/users/new-user/preferences")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["preferences"]) == 3
    assert all(p["opted_in"] for p in data["preferences"])


@pytest.mark.asyncio
async def test_set_and_get_preferences(client):
    set_resp = await client.post(
        "/users/user-x/preferences",
        json={"preferences": [{"channel": "sms", "opted_in": False}]},
    )
    assert set_resp.status_code == 200
    data = set_resp.json()
    sms_pref = next(p for p in data["preferences"] if p["channel"] == "sms")
    assert sms_pref["opted_in"] is False

    get_resp = await client.get("/users/user-x/preferences")
    sms_pref2 = next(p for p in get_resp.json()["preferences"] if p["channel"] == "sms")
    assert sms_pref2["opted_in"] is False


@pytest.mark.asyncio
async def test_set_preferences_is_idempotent_on_repeated_calls(client):
    payload = {"preferences": [{"channel": "email", "opted_in": False}]}
    first = await client.post("/users/user-y/preferences", json=payload)
    second = await client.post("/users/user-y/preferences", json=payload)

    def opted_in_map(resp):
        return {p["channel"]: p["opted_in"] for p in resp.json()["preferences"]}

    assert opted_in_map(first) == opted_in_map(second)
