"""Real agents-service HTTP route + Coordinator workflow, with a fake Gemini SDK.

The harness stays stubbed; the analysis request/response, model adapter, feedback
storage, planning history, and failure events use their real implementations.
"""

import json
from types import SimpleNamespace

import httpx
import pytest

from atlas_coordinator import messages as m
from test_failure_paths import _approved_campaign, _types, API


@pytest.mark.parametrize("broken_model", [False, True])
async def test_analysis_model_response_reaches_coordinator_and_history(client, runner, app, monkeypatch, broken_model):
    # Standalone Coordinator installs do not depend on another service package.
    # Run with PYTHONPATH=../agents-service to exercise this cross-service test.
    create_app = pytest.importorskip("atlas_agents.api.app").create_app
    AgentSettings = pytest.importorskip("atlas_agents.runtime.config").AgentSettings
    calls = []

    class Models:
        async def generate_content(self, **kwargs):
            payload = json.loads(kwargs["contents"])
            calls.append(payload)
            experiment_id = payload["latest_evidence"]["experiment_id"]
            response = {
                "feedback": {
                    "findings": ["Evidence reviewed by analysis."],
                    "hypotheses": [],
                    "recommendations": ["Compare the next feasible rate."],
                },
                "referenced_experiment_ids": [experiment_id],
                "uncertainties": ["No resource evidence."],
            }
            return SimpleNamespace(
                text="bad JSON" if broken_model else json.dumps(response),
                usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=20),
            )

    monkeypatch.setattr(
        "atlas_agents.api.app.gemini_client", lambda *a, **kw: SimpleNamespace(aio=SimpleNamespace(models=Models()))
    )
    agents = create_app(
        AgentSettings(_env_file=None, request_understanding="rules", provisioning="template", analysis="gemini")
    )
    original = app.state.gateway.call

    async def route(name, payload=None, **kwargs):
        if name != "analysis":
            return await original(name, payload, **kwargs)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=agents), base_url="http://agents") as http:
            response = await http.post(
                "/internal/v1/analysis",
                json=payload.model_dump(mode="json"),
                headers={"X-Campaign-Id": kwargs["campaign_id"], "X-Token-Allowance": "500"},
            )
            assert response.status_code == 200, response.text
            return m.AnalysisReply.model_validate(response.json())

    monkeypatch.setattr(app.state.gateway, "call", route)
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    record = await app.state.store.get(campaign_id)
    assert record.status.value == "FINISHED" and calls
    measured = [e for e in record.experiments.values() if e.analysis]
    assert measured and all(e.analysis["mode"] == "gemini" for e in measured)
    if broken_model:
        assert all(e.analysis["status"] == "FAILED" and not e.feedback["findings"] for e in measured)
        assert "analysis.failed" in await _types(client, campaign_id)
    else:
        assert all(e.analysis["status"] == "SUCCEEDED" for e in measured)
        history = (await client.get(f"{API}/{campaign_id}/history")).json()
        assert any("Evidence reviewed by analysis." in h["findings"] for h in history)
    assert any(call["agent"] == "analysis" and call["output_tokens"] == 20 for call in record.agent_calls)
