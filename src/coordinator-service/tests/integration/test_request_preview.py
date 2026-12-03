from atlas_coordinator.clients.http import ServiceCallError

BODY = {"description": "Find capacity of quickpizza with p95 under 50ms", "target": {
    "type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333}}


async def test_preview_uses_agent_without_creating_campaign(client, app, monkeypatch):
    calls = []
    original = app.state.gateway.call

    async def spy(name, payload, **kwargs):
        calls.append((name, payload))
        return await original(name, payload, **kwargs)
    monkeypatch.setattr(app.state.gateway, "call", spy)
    response = await client.post('/api/v1/requests/preview', json=BODY, headers={"X-Dev-User": "preview-user"})
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'RESOLVED'
    assert len(calls) == 1 and calls[0][0] == 'request_understanding'
    assert calls[0][1].user_id == 'preview-user'
    assert calls[0][1].spec == {"target": {**BODY['target'], "env": {}}}
    assert await app.state.store.list_campaigns() == []


async def test_preview_error_is_safe_and_does_not_create_campaign(client, app, monkeypatch):
    async def unavailable(*args, **kwargs):
        raise ServiceCallError('request_understanding', 'private provider diagnostic')
    monkeypatch.setattr(app.state.gateway, 'call', unavailable)
    response = await client.post('/api/v1/requests/preview', json=BODY)
    assert response.status_code == 503
    assert 'private provider diagnostic' not in response.text
    assert await app.state.store.list_campaigns() == []


async def test_empty_preview_rejected(client):
    response = await client.post('/api/v1/requests/preview', json={**BODY, 'description': '   '})
    assert response.status_code == 422
