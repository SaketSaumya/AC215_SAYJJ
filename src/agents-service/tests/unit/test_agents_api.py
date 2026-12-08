"""agents-service internal API (rules mode, no network)."""

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from atlas_agents.api.app import build_agents, create_app  # noqa: E402
from atlas_agents.runtime.config import AgentSettings, check_gemini  # noqa: E402

SPEC = {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
    "workload": {"method": "GET", "path": "/"},
    "constraints": {
        "budget": {"max_experiments": 10, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
        "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 300},
    },
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return TestClient(create_app(AgentSettings(_env_file=None, provisioning="template")))


def test_routes_answer_with_the_shared_contracts(client):
    assert client.get("/readyz").json()["agents"]["request_understanding"] == "rules"
    understood = client.post(
        "/internal/v1/request-understanding",
        json={
            "request_id": "r",
            "user_id": "u",
            "session_id": "s",
            "intent": "capacity of quickpizza for GET / with p95 under 300 ms",
        },
    ).json()
    assert understood["status"] == "RESOLVED"
    context = {
        "campaign_id": "c",
        "campaign_spec": SPEC,
        "iteration": 1,
        # a capacity search up to 1000 rps needs at least 5 experiments (budget forecast)
        "remaining_budget": {"experiments": 10, "runtime_seconds": 600, "cost_usd": 2},
    }
    planned = client.post("/internal/v1/planning", json=context).json()
    assert planned["type"] == "PROPOSE" and planned["proposal"]["load"]["rate_rps"] == 50
    proposed = client.post(
        "/internal/v1/provisioning",
        json={"campaign_id": "c", "deployment_id": "d", "campaign": SPEC, "service": {"cpu": 0.5, "memory_mb": 256}},
    ).json()
    assert proposed["status"] == "PROPOSE" and proposed["compose_yaml"].startswith("name: atlas-")
    evidence = {
        "experiment_id": "e1",
        "quality": {"status": "VALID"},
        "offered_rps": 50,
        "achieved_rps": 50,
        "slo_results": [{"slo": "p95_latency_ms", "limit": 300, "observed": 12, "status": "PASS"}],
    }
    analysis = client.post(
        "/internal/v1/analysis", json={"campaign_id": "c", "campaign_spec": SPEC, "latest_evidence": evidence}
    ).json()
    assert analysis["referenced_experiment_ids"] == ["e1"] and analysis["feedback"]["findings"]


@pytest.mark.parametrize(("route", "field"), [
    ("request-understanding", "request_id"),
    ("planning", "campaign_spec"),
    ("provisioning", "campaign"),
    ("flow-drafting", "description"),
    ("analysis", "campaign_spec"),
])
def test_invalid_contracts_are_rejected(client, route, field):
    response = client.post(f"/internal/v1/{route}", json={})
    assert response.status_code == 422
    assert ["body", field] in [item["loc"] for item in response.json()["detail"]]


@pytest.mark.parametrize(("headers", "detail"), [
    ({"X-Campaign-Id": "other"}, "X-Campaign-Id does not match the analysis campaign"),
    ({"X-Token-Allowance": "-1"}, ["header", "x-token-allowance"]),
])
def test_analysis_rejects_invalid_headers(client, headers, detail):
    response = client.post("/internal/v1/analysis", headers=headers, json={
        "campaign_id": "c", "campaign_spec": SPEC,
        "latest_evidence": {"experiment_id": "e1", "quality": {"status": "VALID"}},
    })
    assert response.status_code == 422
    error = response.json()["detail"]
    assert (error[0]["loc"] if isinstance(error, list) else error) == detail


def test_health_endpoint(client):
    response = client.get("/healthz")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


def test_auto_falls_back_to_rules_when_the_gemini_check_fails(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("atlas_agents.api.app.check_gemini", lambda settings: "ClientError: 402 credits depleted")
    ready = TestClient(create_app(AgentSettings(_env_file=None, provisioning="template"))).get("/readyz").json()
    assert ready["agents"]["request_understanding"] == "rules"
    assert ready["gemini_unavailable"] == "ClientError: 402 credits depleted"


def test_auto_uses_gemini_when_the_check_passes(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("atlas_agents.api.app.check_gemini", lambda settings: None)
    ready = TestClient(create_app(AgentSettings(_env_file=None, provisioning="template"))).get("/readyz").json()
    assert ready["agents"]["request_understanding"] == "gemini" and "gemini_unavailable" not in ready
    assert ready["gemini_model"] == "gemini-3.1-flash-lite"


def test_only_free_tier_models_are_used(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-pro-preview")  # no free tier: refused before any network call
    settings = AgentSettings(_env_file=None, provisioning="template")
    assert "not allowed" in check_gemini(settings)
    ready = TestClient(create_app(settings)).get("/readyz").json()
    assert ready["agents"]["request_understanding"] == "rules" and "not allowed" in ready["gemini_unavailable"]
    monkeypatch.setenv("ATLAS_GEMINI_ALLOWED_MODELS", "gemini-3.1-pro-preview, gemini-3.1-flash-lite")
    assert AgentSettings(_env_file=None, provisioning="template").gemini_allowed_models == (
        "gemini-3.1-pro-preview",
        "gemini-3.1-flash-lite",
    )


def test_the_planning_backend_owns_its_retries(monkeypatch):
    calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("atlas_agents.api.app.gemini_client", lambda settings, **kw: calls.append(kw) or object())
    build_agents(
        AgentSettings(_env_file=None, request_understanding="rules", planning="gemini", provisioning="template")
    )
    assert calls == [{"sdk_retries": False}]  # no SDK retries under the backend's own 429/503 loop


def test_gemini_mode_routes_capacity_search_to_rules(monkeypatch):
    from atlas_agents.planning.agent import GeminiPlanningBackend
    from atlas_agents.runtime.rules import RuleBasedPlanningBackend

    monkeypatch.setattr("atlas_agents.api.app.gemini_client", lambda *args, **kwargs: object())
    gemini_rates = []

    async def generate(self, context):
        gemini_rates.append(context.campaign_spec.workload.target_rps)
        return await RuleBasedPlanningBackend().generate(context)

    async def review(self, context, decision):
        return await RuleBasedPlanningBackend().review(context, decision)

    monkeypatch.setattr(GeminiPlanningBackend, "generate", generate)
    monkeypatch.setattr(GeminiPlanningBackend, "review", review)
    client = TestClient(create_app(AgentSettings(
        _env_file=None, request_understanding="rules", planning="gemini", provisioning="template",
    )))
    context = {
        "campaign_id": "c",
        "campaign_spec": SPEC,
        "iteration": 1,
        "remaining_budget": {"experiments": 10, "runtime_seconds": 600, "cost_usd": 2},
    }
    capacity = client.post("/internal/v1/planning", json=context).json()
    assert capacity["type"] == "PROPOSE"
    assert capacity["proposal"]["load"]["rate_rps"] == 50
    assert gemini_rates == []

    context["campaign_spec"] = {
        **SPEC,
        "objective": {"type": "performance_characterization"},
        "workload": {**SPEC["workload"], "target_rps": 25},
    }
    fixed_rate = client.post("/internal/v1/planning", json=context).json()
    assert fixed_rate["type"] == "PROPOSE"
    assert fixed_rate["proposal"]["load"]["rate_rps"] == 25
    assert gemini_rates == [25]


def test_provisioning_defaults_to_gemini_without_nested_sdk_retries(monkeypatch):
    from atlas_agents.provisioning.agent import GeminiGenerator

    calls = []
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr("atlas_agents.api.app.gemini_client", lambda settings, **kw: calls.append(kw) or object())
    agents = build_agents(AgentSettings(_env_file=None, request_understanding="rules"))
    assert isinstance(agents["provisioning"].generator, GeminiGenerator)
    assert agents["provisioning"].timeout_seconds == 240
    assert calls == [{"sdk_retries": False}]


def test_default_provisioning_requires_key_without_silent_template_fallback(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        build_agents(AgentSettings(_env_file=None, request_understanding="rules"))
