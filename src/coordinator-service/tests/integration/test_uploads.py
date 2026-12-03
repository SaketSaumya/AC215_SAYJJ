import hashlib

import pytest

from atlas_coordinator.workflow import commands
from atlas_agents.request_understanding.service import RequestUnderstandingAgent


async def test_upload_ownership_preview_and_campaign_persistence(
    client, app, settings, tmp_path, image_archive, monkeypatch
):
    settings.upload_root = str(tmp_path / "uploads")
    path = image_archive()
    response = await client.post("/api/v1/uploads", content=path.read_bytes())
    assert response.status_code == 201, response.text
    upload_id = response.json()["upload_id"]
    assert response.json()["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert "path" not in response.json()
    target = {"type": "docker_image", "port": 80}
    calls = []
    original = app.state.gateway.call

    async def call(name, payload, **kw):
        if name == "request_understanding":
            calls.append(payload)
            assert payload.upload is not None
            # Exercise real request understanding, never a stub that invents an image.

            class Extractor:
                async def extract(self, prompt):
                    return {
                        "target": {"type": "docker_image", "port": 80},
                        "specs": [
                            {
                                "objective": {"type": "performance_characterization"},
                                "workload": {"method": "GET", "path": "/", "target_rps": 10},
                            }
                        ],
                    }

            return await RequestUnderstandingAgent(Extractor()).understand(payload)
        return await original(name, payload, **kw)

    monkeypatch.setattr(app.state.gateway, "call", call)
    other = await client.post(
        "/api/v1/campaigns", json={"upload_id": upload_id, "spec": {"target": target}}, headers={"X-Dev-User": "other"}
    )
    assert other.status_code == 404
    preview = await client.post(
        "/api/v1/requests/preview", json={"description": "test at 10 rps", "target": target, "upload_id": upload_id}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["specs"][0]["target"]["upload"]["sha256"] == response.json()["sha256"]
    assert await app.state.store.list_campaigns() == []
    # Structured form path needs no Gemini, and carries the upload on every understanding round.
    spec = {
        "target": target,
        "specs": [
            {
                "objective": {"type": "performance_characterization"},
                "workload": {"method": "GET", "path": "/", "target_rps": rate},
            }
            for rate in (10, 20)
        ],
    }
    created = await client.post("/api/v1/campaigns", json={"upload_id": upload_id, "spec": spec})
    assert created.status_code == 202, created.text
    record = await app.state.store.get(created.json()["id"])
    assert record.upload and record.upload.sha256 == response.json()["sha256"]
    await app.state.runner.run_until_idle()
    record = await app.state.store.get(record.id)
    assert calls and all(p.upload == record.upload for p in calls)
    assert record.phase.value == "AWAITING_APPROVAL", record.pending_questions
    assert all(s["target"]["upload"]["sha256"] == record.upload.sha256 for s in record.latest_spec.specs)
    commands.approve(record, record.owner_id, record.latest_spec.version, settings.default_service)
    siblings = commands.spawn_siblings(record, settings.default_service)
    assert len(siblings) == 1 and siblings[0].upload == record.upload
    assert siblings[0].upload_id == upload_id


@pytest.mark.parametrize("data", [b"", b"fake docker tar"])
async def test_invalid_upload_never_persisted(client, settings, tmp_path, data):
    settings.upload_root = str(tmp_path / "uploads")
    response = await client.post("/api/v1/uploads", content=data)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UPLOAD_INVALID"
    assert not [p for p in (tmp_path / "uploads").rglob("*") if p.is_file()]


async def test_dummy_manifest_tar_and_unknown_id_rejected(client, settings, tmp_path, image_archive):
    settings.upload_root = str(tmp_path / "uploads")
    path = image_archive(mutate=lambda e: e.update({"manifest.json": b"[]"}))
    response = await client.post("/api/v1/uploads", content=path.read_bytes())
    assert response.status_code == 422
    response = await client.post("/api/v1/campaigns", json={"upload_id": "../escape", "intent": "test"})
    assert response.status_code == 404
