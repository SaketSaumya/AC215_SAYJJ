"""Admin API for the running-endpoint allowlist (stubbed harness): admins see and change it, users cannot."""

ADMIN = {"X-Dev-Role": "admin", "X-Dev-User": "dev-user"}
ROUTE = "/api/v1/admin/endpoints"


async def test_only_admins_see_or_change_the_allowlist(client):
    assert (await client.get(ROUTE)).status_code == 403
    assert (await client.post(ROUTE, json={"url": "https://staging.example.com"})).status_code == 403
    assert (await client.delete(ROUTE, params={"origin": "http://quickpizza:3333"})).status_code == 403


async def test_an_admin_adds_and_removes_an_endpoint_and_new_tests_see_it(client):
    listing = (await client.get(ROUTE, headers=ADMIN)).json()
    assert listing["editable"] is True
    assert listing["items"] == [{"origin": "http://quickpizza:3333", "source": "config", "note": ""}]

    added = await client.post(ROUTE, json={"url": "HTTPS://Staging.Example.com/", "note": "shop"}, headers=ADMIN)
    assert added.status_code == 201, added.text
    assert added.json()["origin"] == "https://staging.example.com"
    assert added.json()["added_by"] == "dev@atlas.local"  # recorded from the signed-in admin, not the request
    offered = (await client.get("/api/v1/targets/endpoints")).json()["items"]
    assert "https://staging.example.com" in offered

    removed = await client.delete(ROUTE, params={"origin": "https://staging.example.com"}, headers=ADMIN)
    assert removed.status_code == 200
    assert "https://staging.example.com" not in (await client.get("/api/v1/targets/endpoints")).json()["items"]


async def test_bad_changes_are_explained(client):
    bad = await client.post(ROUTE, json={"url": "https://staging.example.com/api"}, headers=ADMIN)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_ENDPOINT"
    configured = await client.delete(ROUTE, params={"origin": "http://quickpizza:3333"}, headers=ADMIN)
    assert configured.status_code == 422 and "configuration" in configured.json()["error"]["message"]


async def test_a_read_only_allowlist_is_reported_as_such(client, app):
    app.state.gateway.stubs.allowlist_editable = False
    assert (await client.get(ROUTE, headers=ADMIN)).json()["editable"] is False
    refused = await client.post(ROUTE, json={"url": "https://staging.example.com"}, headers=ADMIN)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "ALLOWLIST_READ_ONLY"


async def test_deployment_checks_count_active_campaigns_without_signing_in(client):
    assert (await client.get("/readyz/campaigns")).json() == {"active_campaigns": 0}
    created = await client.post("/api/v1/campaigns", json={"intent": "Find the capacity of quickpizza"},
                                headers={"X-Dev-User": "someone-else"})
    assert created.status_code == 202, created.text
    assert (await client.get("/readyz/campaigns")).json() == {"active_campaigns": 1}  # every owner's, no headers
