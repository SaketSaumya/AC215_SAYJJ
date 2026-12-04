import pytest

from test_campaign_flow import API, _create


async def test_health_and_campaign_event_cursor(client, runner):
    health = await client.get("/healthz")
    assert health.status_code == 200 and health.json() == {"status": "ok"}
    ready = await client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["stubbed_services"] == ["agents", "harness"]
    assert (await client.get("/readyz/campaigns")).json() == {"active_campaigns": 0}

    campaign_id = await _create(client, intent="capacity of quickpizza")
    url = f"{API}/{campaign_id}"
    await runner.run_until_idle()
    assert (await client.get("/readyz/campaigns")).json() == {"active_campaigns": 1}

    first = await client.get(f"{url}/events", params={"limit": 1})
    assert first.status_code == 200
    page = first.json()
    [event] = page["items"]
    assert event["type"] == "campaign.created"
    assert page["last_seq"] == event["seq"]
    next_page = (await client.get(f"{url}/events", params={"after": page["last_seq"]})).json()
    assert next_page["items"] and all(event["seq"] > page["last_seq"] for event in next_page["items"])
    cursor = next_page["last_seq"]
    assert (await client.get(f"{url}/events", params={"after": cursor})).json() == {"items": [], "last_seq": cursor}

    versions = (await client.get(f"{url}/specs")).json()
    response = await client.get(f"{url}/specs/{versions[-1]['version']}")
    assert response.status_code == 200 and response.json() == versions[-1]
    for path, status, code in (
        ("report", 409, "INVALID_STATE"),
        ("specs/999", 404, "NOT_FOUND"),
        ("runs/missing", 404, "NOT_FOUND"),
    ):
        response = await client.get(f"{url}/{path}")
        assert response.status_code == status
        assert response.json()["error"]["code"] == code


async def test_dev_login_and_admin_campaign_listing(client):
    owner = {"X-Dev-User": "api-owner"}
    login = await client.post("/api/v1/auth/dev-login", json={}, headers=owner)
    assert login.status_code == 200
    assert login.json()["id"] == "api-owner" and login.json()["role"] == "user"
    assert (await client.get("/api/v1/me", headers=owner)).json() == login.json()
    created = await client.post(API, json={"intent": "capacity of quickpizza"}, headers=owner)
    assert created.status_code == 202

    forbidden = await client.get("/api/v1/admin/campaigns", headers=owner)
    assert forbidden.status_code == 403 and forbidden.json()["error"]["code"] == "FORBIDDEN"
    listing = await client.get("/api/v1/admin/campaigns", headers={"X-Dev-User": "admin", "X-Dev-Role": "admin"})
    assert listing.status_code == 200
    assert [campaign["id"] for campaign in listing.json()["items"]] == [created.json()["id"]]


@pytest.mark.parametrize(
    ("method", "path", "payload", "location"),
    [
        ("GET", API, {}, ["query", "limit"]),
        ("POST", API, {"intent": []}, ["body", "intent"]),
        (
            "POST",
            "/api/v1/requests/preview",
            {
                "description": "Analyze this",
                "target": {
                    "type": "endpoint",
                    "url": "https://sample.example.test",
                    "health_path": "https://sample.example.test/health",
                },
            },
            ["body", "target", "health_path"],
        ),
    ],
)
async def test_invalid_request_uses_public_error_envelope(client, method, path, payload, location):
    response = await client.request(method, path, params={"limit": 101} if method == "GET" else None, json=payload)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert any(detail["loc"] == location for detail in error["details"])
