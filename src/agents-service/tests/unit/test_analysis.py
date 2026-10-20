"""Analysis service and Gemini adapter: fake models, real contracts, no network."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from atlas_contracts.analysis import AnalysisContent, AnalysisContext, AnalysisResult
from atlas_contracts.planning import ExperimentSummary
from atlas_agents.analysis.agent import AnalysisCompletion, GeminiAnalysisBackend
from atlas_agents.analysis.service import ResultAnalysisAgent
from atlas_agents.api.app import create_app
from atlas_agents.runtime.config import AgentSettings
from test_agents_api import SPEC


@pytest.fixture
def context():
    return AnalysisContext(
        campaign_id="campaign-1",
        campaign_spec=deepcopy(SPEC),
        latest_evidence={
            "campaign_id": "campaign-1",
            "experiment_id": "e2",
            "quality": {"status": "VALID", "issues": []},
            "execution_status": "SUCCEEDED",
            "offered_rps": 100,
            "achieved_rps": 100,
            "slo_results": [{"slo": "p95_latency_ms", "limit": 300, "observed": 200, "status": "PASS"}],
            "metrics": [{"name": "LATENCY", "type": "p95", "value": 200, "unit": "ms"}],
        },
    )


def history_row(experiment_id="e1"):
    return ExperimentSummary(
        experiment_id=experiment_id,
        iteration=1,
        status="FINISHED",
        quality="VALID",
        proposal={
            "hypothesis": "measure",
            "load": {
                "rate_rps": 50,
                "duration_seconds": 20,
                "warmup_seconds": 5,
                "pre_allocated_vus": 10,
                "max_vus": 100,
            },
        },
        offered_rps=50,
        achieved_rps=50,
        p95_latency_ms=100,
        slo_passed=True,
    )


def content(refs=None):
    return AnalysisContent(
        feedback={
            "findings": ["The latest p95 is 200 ms at 100 RPS."],
            "hypotheses": ["Queueing may contribute (unverified)."],
            "recommendations": ["Compare another rate within the approved limits."],
        },
        referenced_experiment_ids=["e2"] if refs is None else refs,
        uncertainties=["No resource measurements are available."],
    )


class FakeBackend:
    def __init__(self, output=None, error=None):
        self.output, self.error, self.calls = output or content(), error, []

    async def analyze(self, context, history, max_output_tokens):
        self.calls.append((context, history, max_output_tokens))
        if self.error:
            raise self.error
        return AnalysisCompletion(
            self.output, [{"agent": "analysis", "model": "fake", "input_tokens": 10, "output_tokens": 20}]
        )


class FakeHistory:
    def __init__(self, rows=None, error=None):
        self.rows, self.error, self.calls = rows or [], error, []

    async def history(self, campaign_id, limit):
        self.calls.append((campaign_id, limit))
        if self.error:
            raise self.error
        return self.rows


async def test_service_uses_scoped_history_and_validates_provenance(context):
    history = FakeHistory([history_row(), history_row("e2")])
    backend = FakeBackend(content(["e1", "e2"]))
    result = await ResultAnalysisAgent(backend, history=history).analyze(context, token_allowance=500)
    assert result.status == "SUCCEEDED" and result.mode == "gemini"
    assert history.calls == [("campaign-1", 20)]
    assert [r.experiment_id for r in backend.calls[0][1]] == ["e1"]  # latest is not duplicated as past history
    assert backend.calls[0][2] == 500 and result.usage[0]["output_tokens"] == 20


@pytest.mark.parametrize("quality", ["INVALID", None])
async def test_unusable_evidence_never_calls_model_or_database(context, quality):
    context.latest_evidence["quality"]["status"] = quality
    backend, history = FakeBackend(), FakeHistory()
    result = await ResultAnalysisAgent(backend, history=history).analyze(context)
    assert result.status == "SKIPPED" and result.reason == "NO_USABLE_EVIDENCE"
    assert not backend.calls and not history.calls and not result.feedback.findings


async def test_partial_and_missing_history_are_explicit(context):
    context.latest_evidence["quality"]["status"] = "PARTIAL"
    result = await ResultAnalysisAgent(FakeBackend()).analyze(context)
    assert any("PARTIAL" in s for s in result.uncertainties)
    assert any("latest evidence only" in s for s in result.uncertainties)


@pytest.mark.parametrize("refs", [["made-up"], []])
async def test_unknown_or_absent_citations_are_rejected(context, refs):
    result = await ResultAnalysisAgent(FakeBackend(content(refs))).analyze(context)
    assert result.status == "FAILED" and result.reason == "UNKNOWN_REFERENCES"
    assert not result.feedback.findings


async def test_history_failure_does_not_silently_become_model_success(context):
    backend = FakeBackend()
    result = await ResultAnalysisAgent(backend, history=FakeHistory(error=RuntimeError("private DB URL"))).analyze(
        context
    )
    assert result.status == "FAILED" and result.reason == "HISTORY_UNAVAILABLE" and not backend.calls
    assert "private DB URL" not in result.model_dump_json()


@pytest.mark.parametrize("where", ["model", "history"])
async def test_total_deadline_covers_model_and_history(context, where):
    class Slow:
        async def analyze(self, *args):
            await asyncio.sleep(10)

        async def history(self, *args):
            await asyncio.sleep(10)

    agent = ResultAnalysisAgent(
        Slow() if where == "model" else FakeBackend(),
        history=Slow() if where == "history" else None,
        timeout_seconds=0.01,
    )
    result = await agent.analyze(context)
    assert result.status == "FAILED" and result.reason == "TIMEOUT"


async def test_model_error_is_explicit_without_secret_exception_text(context, caplog):
    result = await ResultAnalysisAgent(FakeBackend(error=RuntimeError("secret-api-key"))).analyze(context)
    assert result.status == "FAILED" and result.mode == "gemini" and result.reason == "MODEL_ERROR"
    assert "secret-api-key" not in result.model_dump_json() + caplog.text


async def test_zero_token_allowance_never_invokes_model(context):
    backend = FakeBackend()
    result = await ResultAnalysisAgent(backend).analyze(context, token_allowance=0)
    assert result.reason == "TOKEN_BUDGET_EXHAUSTED" and not backend.calls


async def test_rules_mode_keeps_existing_feedback_shape(context):
    result = await ResultAnalysisAgent().analyze(context)
    assert result.status == "SUCCEEDED" and result.mode == "rules"
    assert result.referenced_experiment_ids == ["e2"]
    assert result.feedback.findings and result.usage[0]["model"] == "rules"


class FakeModels:
    def __init__(self, text):
        self.text, self.calls = text, []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            text=self.text, usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=30)
        )


async def test_gemini_adapter_uses_structured_schema_and_redacts_credentials(context):
    # Workload credentials and arbitrary file paths must not enter model input.
    raw = context.model_dump(mode="json")
    raw["campaign_spec"]["workload"]["headers"] = {"Authorization": "secret-bearer"}
    raw["campaign_spec"]["target"]["env"] = {"PASSWORD": "secret-env"}
    raw["latest_evidence"]["artifacts"] = [{"path": "/private/secret-log"}]
    context = AnalysisContext.model_validate(raw)
    models = FakeModels(content().model_dump_json())
    backend = GeminiAnalysisBackend(SimpleNamespace(aio=SimpleNamespace(models=models)), "test-model")
    result = await ResultAnalysisAgent(backend, history=FakeHistory([history_row()])).analyze(context)
    assert result.status == "SUCCEEDED" and result.usage[0]["input_tokens"] == 12
    call = models.calls[0]
    assert call["config"]["response_json_schema"]["properties"]["feedback"]
    assert call["config"]["max_output_tokens"] == 2048
    assert "secret-" not in call["contents"] and "secret-log" not in call["contents"]
    assert json.loads(call["contents"])["history"][0]["experiment_id"] == "e1"
    # Verify these options are accepted by the installed SDK, without a network call.
    from google.genai import types

    types.GenerateContentConfig(**call["config"])


@pytest.mark.parametrize(
    "text",
    [
        "not JSON",
        "{}",
        '{"feedback": {"findings": [123]}}',
        json.dumps({**content().model_dump(), "authorize_run": True}),
    ],
)
async def test_invalid_model_output_does_not_enter_feedback(context, text):
    backend = GeminiAnalysisBackend(SimpleNamespace(aio=SimpleNamespace(models=FakeModels(text))), "test-model")
    result = await ResultAnalysisAgent(backend).analyze(context)
    assert result.status == "FAILED" and result.reason == "INVALID_MODEL_OUTPUT"
    assert result.usage[0]["output_tokens"] == 30  # Bad JSON still consumed model tokens.


def test_api_requires_campaign_context_and_enforces_campaign_header(context):
    settings = AgentSettings(_env_file=None, request_understanding="rules", provisioning="template")
    with TestClient(create_app(settings)) as client:
        assert client.post("/internal/v1/analysis", json={"latest_evidence": {}}).status_code == 422
        assert (
            client.post(
                "/internal/v1/analysis",
                json=context.model_dump(mode="json"),
                headers={"X-Campaign-Id": "another-campaign"},
            ).status_code
            == 422
        )


def test_gemini_mode_is_wired_to_api_with_token_allowance(context, monkeypatch):
    models = FakeModels(content().model_dump_json())
    aio = SimpleNamespace(models=models, aclose=AsyncMock())
    monkeypatch.setattr("atlas_agents.api.app.gemini_client", lambda *a, **kw: SimpleNamespace(aio=aio))
    settings = AgentSettings(_env_file=None, request_understanding="rules", provisioning="template", analysis="gemini")
    with TestClient(create_app(settings)) as client:
        assert client.get("/readyz").json()["agents"]["analysis"] == "gemini"
        response = client.post(
            "/internal/v1/analysis",
            json=context.model_dump(mode="json"),
            headers={"X-Campaign-Id": "campaign-1", "X-Token-Allowance": "400"},
        )
        assert response.status_code == 200
        result = AnalysisResult.model_validate(response.json())
        assert result.mode == "gemini" and result.status == "SUCCEEDED"
        assert models.calls[0]["config"]["max_output_tokens"] == 400
    aio.aclose.assert_awaited_once()


def test_analysis_gemini_mode_requires_configured_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = AgentSettings(_env_file=None, request_understanding="rules", provisioning="template", analysis="gemini")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        create_app(settings)


def test_context_cannot_mix_campaigns(context):
    raw = context.model_dump(mode="json")
    raw["latest_evidence"]["campaign_id"] = "another-campaign"
    with pytest.raises(ValidationError):
        AnalysisContext.model_validate(raw)
