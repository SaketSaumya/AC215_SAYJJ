"""harness-service internal API without Docker: validation, policy, deployment and run guards."""

import pytest
import yaml

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from atlas_contracts.compose import bundle_hash, compose_document, deployment_names  # noqa: E402
from atlas_contracts.provisioning import ProvisioningContext  # noqa: E402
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
    cancelled = client.post("/internal/v1/runs/nope/cancel", json={"reason": "test"})
    assert cancelled.status_code == 404 and cancelled.json() == {"detail": "unknown run"}


def test_health_and_readiness(client, tmp_path):
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["runtime_dir"] == str(tmp_path.resolve())
    assert ready.json()["active_runs"] == 0


def test_provisioning_authorizes_the_original_context_and_rejects_a_changed_bundle(client):
    context = ProvisioningContext(campaign_id="c", deployment_id="d", campaign=SPEC)
    compose_yaml = yaml.safe_dump(compose_document(context))
    proposal = {
        "campaign_id": "c", "deployment_id": "d", "status": "PROPOSE",
        "service_name": deployment_names(context)[1], "compose_yaml": compose_yaml,
    }
    payload = {"context": context.model_dump(mode="json"), "proposal": proposal}
    authorized = client.post("/internal/v1/provisioning/authorize", json=payload)
    assert authorized.status_code == 200, authorized.text
    bundle = authorized.json()
    assert bundle["context"] == payload["context"]
    assert bundle["bundle_sha256"] == bundle_hash(compose_yaml)

    bad_proposal = {**proposal, "deployment_id": "other"}
    rejected = client.post("/internal/v1/provisioning/authorize", json={**payload, "proposal": bad_proposal})
    assert rejected.status_code == 422 and "identity" in rejected.json()["detail"]

    rejected = client.post("/internal/v1/deployments", json={**bundle, "compose_yaml": compose_yaml + "\n# changed"})
    assert rejected.status_code == 422 and "hash" in rejected.json()["detail"]
    assert client.get("/internal/v1/deployments/c/d").status_code == 404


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


# ---------- evidence route: raw metrics come back from the artifact bucket ----------

def _kubernetes_client(tmp_path, monkeypatch, bucket):
    """The app as it runs on GKE (Kubernetes Executor), with an in-memory bucket and no cluster."""
    from atlas_harness.api import app as app_module
    from atlas_harness.executor.k6.k8s_runtime import K8sK6Runtime, K8sRuntimeSettings

    def runtime(settings, root):
        return K8sK6Runtime(
            K8sRuntimeSettings(state_dir=root / "executor" / "runs", bucket=settings.artifact_bucket),
            kube=object(), store=bucket,
        )

    monkeypatch.setattr(app_module, "build_runtime", runtime)
    settings = HarnessSettings(runtime_dir=tmp_path, probe_endpoints=False, executor_backend="kubernetes",
                               artifact_bucket="atlas-artifacts", artifact_prefix="campaigns", _env_file=None)
    return TestClient(create_app(settings))


def test_evidence_route_fetches_raw_metrics_from_the_bucket(tmp_path, monkeypatch):
    from test_result_retrieval import REMOTE, _cloud_bucket, _request

    bucket = _cloud_bucket()
    lost = tmp_path / "executor" / "runs" / "abc" / "metrics.json.gz"  # recorded by the Executor, no longer on disk
    with _kubernetes_client(tmp_path, monkeypatch, bucket) as client:
        response = client.post("/internal/v1/evidence", json=_request(lost))
        again = client.post("/internal/v1/evidence", json=_request(lost))
    assert response.status_code == 200 and again.json() == response.json()
    evidence = response.json()
    assert evidence["quality"]["status"] == "VALID" and evidence["requests"] == 100
    assert evidence["artifacts"]["raw_metrics"] == REMOTE["raw_metrics"]
    assert len(bucket.downloads) == 1 and lost.is_file()  # fetched once, then served from the cache


def test_evidence_route_answers_503_when_the_bucket_cannot_be_read(tmp_path, monkeypatch):
    from test_result_retrieval import Bucket, _request

    with _kubernetes_client(tmp_path, monkeypatch, Bucket(fail=True)) as client:
        response = client.post("/internal/v1/evidence", json=_request(tmp_path / "gone" / "metrics.json.gz"))
    # Retryable for the Coordinator; never recorded as an INVALID measurement.
    assert response.status_code == 503 and "raw metrics" in response.json()["detail"]


def test_evidence_route_on_the_local_backend_never_looks_for_a_bucket(client, tmp_path):
    from test_result_retrieval import _request

    evidence = client.post("/internal/v1/evidence", json=_request(tmp_path / "gone" / "metrics.json.gz")).json()
    assert evidence["quality"] == {"status": "INVALID", "issues": ["no k6 metrics file"], "retryable": False}


def endpoint_spec(url):
    return {**SPEC, "target": {"type": "endpoint", "url": url},
            "workload": {"method": "GET", "path": "/", "target_rps": 10}}


def validate(client, url):
    return client.post("/internal/v1/request-validation",
                       json={"request_id": "r", "user_id": "u", "specs": [endpoint_spec(url)], "total_budget_usd": 5})


def test_an_administrator_added_endpoint_is_allowed_at_once_and_removed_at_once(client):
    assert validate(client, "https://staging.example.com").json()["status"] == "REJECTED"
    added = client.post("/internal/v1/endpoint-allowlist",
                        json={"url": "https://staging.example.com", "note": "shop", "added_by": "ana@atlas.local"})
    assert added.status_code == 201 and added.json()["origin"] == "https://staging.example.com"
    assert "https://staging.example.com" in client.get("/internal/v1/endpoints").json()["items"]
    listing = client.get("/internal/v1/endpoint-allowlist").json()
    assert listing["editable"] is True
    assert {e["origin"]: e["source"] for e in listing["items"]}["https://staging.example.com"] == "admin"
    assert validate(client, "https://staging.example.com").json()["status"] == "ACCEPTED"
    removed = client.post("/internal/v1/endpoint-allowlist/remove",
                          json={"origin": "https://staging.example.com", "removed_by": "ana@atlas.local"})
    assert removed.status_code == 200
    assert validate(client, "https://staging.example.com").json()["status"] == "REJECTED"


def test_endpoint_allowlist_rejects_bad_changes(client):
    bad = client.post("/internal/v1/endpoint-allowlist", json={"url": "https://x.example.com/path", "added_by": "a"})
    assert bad.status_code == 422 and "origin" in bad.json()["detail"]
    configured = client.get("/internal/v1/endpoints").json()["items"][0]
    kept = client.post("/internal/v1/endpoint-allowlist/remove", json={"origin": configured, "removed_by": "a"})
    assert kept.status_code == 422 and "configuration" in kept.json()["detail"]


def test_a_read_only_allowlist_refuses_changes(tmp_path):
    settings = HarnessSettings(runtime_dir=tmp_path, probe_endpoints=False, endpoint_allowlist_editable=False,
                               _env_file=None)
    with TestClient(create_app(settings)) as c:
        assert c.get("/internal/v1/endpoint-allowlist").json()["editable"] is False
        refused = c.post("/internal/v1/endpoint-allowlist", json={"url": "https://x.example.com", "added_by": "a"})
        assert refused.status_code == 403
