from unittest.mock import patch

import pytest

from atlas_agents.runtime.config import AgentSettings, gemini_client


def test_vertex_uses_identity_not_api_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "must-not-use")
    settings = AgentSettings(llm_provider="vertex", vertex_project="atlas-513600")
    with patch("google.genai.Client") as client:
        gemini_client(settings, sdk_retries=False)
    kwargs = client.call_args.kwargs
    assert kwargs["vertexai"] is True
    assert kwargs["project"] == "atlas-513600"
    assert kwargs["location"] == "global"
    assert "api_key" not in kwargs
    assert kwargs["http_options"].retry_options.attempts == 1
    assert settings.gemini_model == "gemini-3.5-flash-lite"


def test_vertex_missing_project_fails():
    settings = AgentSettings(llm_provider="vertex", vertex_project=None)
    with pytest.raises(ValueError, match="ATLAS_VERTEX_PROJECT"):
        gemini_client(settings)


def test_developer_still_uses_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch("google.genai.Client") as client:
        gemini_client(AgentSettings(llm_provider="developer"))
    assert client.call_args.kwargs["api_key"] == "test-key"


def test_direct_adapters_use_shared_vertex_factory(monkeypatch):
    monkeypatch.setenv("ATLAS_LLM_PROVIDER", "vertex")
    monkeypatch.setenv("ATLAS_VERTEX_PROJECT", "atlas-513600")
    from atlas_agents.request_understanding.agent import GeminiLLM
    from atlas_agents.planning.agent import GeminiPlanningBackend
    with patch("google.genai.Client") as client:
        assert GeminiLLM().model == "gemini-3.5-flash-lite"
        assert GeminiPlanningBackend().model == "gemini-3.5-flash-lite"
    assert client.call_count == 2
    assert all(c.kwargs["vertexai"] for c in client.call_args_list)
