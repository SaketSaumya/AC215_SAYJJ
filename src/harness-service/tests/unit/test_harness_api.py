"""harness-service internal API without Docker: validation, policy, deployment and run guards."""

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from atlas_harness.api.app import create_app  # noqa: E402
from atlas_harness.config import HarnessSettings  # noqa: E402

from test_basic_policy import SPEC, _body  # noqa: E402


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(HarnessSettings(runtime_dir=tmp_path, probe_endpoints=False, _env_file=None))) as c:
        yield c


def test_validation_and_policy_routes(client):
    validation = client.post(
        "/internal/v1/request-validation",
        json={"request_id": "r", "user_id": "u", "specs": [SPEC], "total_budget_usd": 5},
    ).json()
    assert validation["status"] == "ACCEPTED"
    assert client.post("/internal/v1/policy/decisions", json=_body()).json()["status"] == "APPROVED"


def test_unknown_deployments_and_runs(client):
    assert client.get("/internal/v1/deployments/c/d").status_code == 404
    assert client.delete("/internal/v1/deployments/c/d").json()["status"] == "DELETED"  # idempotent delete
    assert client.get("/internal/v1/runs/nope").status_code == 404


def test_executor_refuses_runs_the_policy_did_not_authorize(client):
    run = {
        "campaign_id": "c1",
        "experiment_id": "e1",
        "run_id": "not-authorized",
        "campaign_spec": SPEC,
        "experiment_spec": _body()["experiment_spec"],
        "deployment": {
            "campaign_id": "c1",
            "deployment_id": "d1",
            "status": "READY",
            "project_name": "atlas-x",
            "service_name": "target-x",
            "service_endpoint": "http://target-x:3333",
            "host_endpoint": "http://127.0.0.1:49152",
            "container_ids": ["abc"],
        },
    }
    response = client.post("/internal/v1/runs", json=run)
    assert response.status_code == 403 and "not authorized" in response.json()["detail"]



def test_orphan_endpoint_requires_inventory_and_safe_age(client):
    assert client.post("/internal/v1/cleanup/orphans", json={}).status_code == 422
    assert client.post("/internal/v1/cleanup/orphans", json={
        "active_campaign_ids": [], "older_than_seconds": 0,
    }).status_code == 422
    response = client.post("/internal/v1/cleanup/orphans", json={"active_campaign_ids": []})
    assert response.status_code == 200 and response.json() == {"deleted": 0, "failed": 0, "skipped": 0}
