"""POST /api/v1/flows/draft: the Flow Drafting agent through the coordinator (stubbed agents-service)."""

from atlas_coordinator.clients.http import ServiceCallError

DOC = '{"openapi": "3.0.0", "paths": {"/pet/{petId}": {"get": {"responses": {"200": {}}}}}}'
BODY = {"description": "Look up a pet", "api_document": DOC, "inputs": [{"name": "password", "secret": True}]}
FLOW = {"name": "Tried", "inputs": [{"name": "password", "value": "hunter2", "secret": True}],
        "steps": [{"name": "Look up", "method": "GET", "path": "/pet/1"}]}


async def test_draft_returns_a_flow_and_creates_nothing(client, app):
    response = await client.post("/api/v1/flows/draft", json=BODY)
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["status"] == "DRAFTED" and reply["flow"]["steps"][0]["path"] == "/pet/1"
    assert reply["flow"]["inputs"] == [{"name": "password", "value": "", "secret": True}]
    assert await app.state.store.list_campaigns() == []


async def test_repair_blanks_input_values_before_the_agent(client, app, monkeypatch):
    sent = []
    original = app.state.gateway.call

    async def spy(name, payload, **kwargs):
        sent.append(payload)
        return await original(name, payload, **kwargs)

    monkeypatch.setattr(app.state.gateway, "call", spy)
    response = await client.post("/api/v1/flows/draft", json={
        **BODY, "current_flow": FLOW,
        "failure": {"step_index": 0, "reason": "HTTP 404 (expected 2xx)", "sample": "{}"}})
    assert response.status_code == 200, response.text
    assert "hunter2" not in sent[0].model_dump_json() and sent[0].current_flow.inputs[0].value == ""
    assert "hunter2" not in response.text


async def test_bad_requests_are_refused(client):
    assert (await client.post("/api/v1/flows/draft", json={**BODY, "description": "  "})).status_code == 422
    assert (await client.post("/api/v1/flows/draft", json={**BODY, "api_document": ""})).status_code == 422
    bad = await client.post("/api/v1/flows/draft", json={**BODY, "current_flow": FLOW,
                                                         "failure": {"step_index": 3, "reason": "x"}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_FLOW_DRAFT_REQUEST"
    assert "hunter2" not in bad.text


async def test_agent_errors_are_safe(client, app, monkeypatch):
    async def down(*args, **kwargs):
        raise ServiceCallError("flow_drafting", "private provider diagnostic")

    monkeypatch.setattr(app.state.gateway, "call", down)
    response = await client.post("/api/v1/flows/draft", json=BODY)
    assert response.status_code == 503 and "private provider diagnostic" not in response.text
