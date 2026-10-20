import asyncio
import copy

import pytest
import yaml
from pydantic import ValidationError

from atlas_agents.provisioning.agent import GeminiGenerator, TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.compose import check_manifests, compose_document, deployment_names
from atlas_contracts.provisioning import (
    DeploymentStatus, ProvisioningContext, ProvisioningResult, ProvisioningStatus,
    ProvisioningWorkerResult, ServiceResources,
)
from atlas_contracts.request import CampaignRequest
from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_harness.request_validator.validator import RequestValidator


def context(**target):
    spec = CampaignSpec.model_validate({
        "target": {"type": "docker_image", "image": "nginx:alpine", "port": 80, **target},
        "objective": {"type": "performance_characterization"},
        "workload": {"method": "GET", "path": "/", "target_rps": 10},
        "constraints": {"budget": {"max_experiments": 1, "max_total_runtime_sec": 60, "max_cost_usd": 1},
                        "execution": {"max_rps": 100, "max_concurrency": 10, "max_experiment_duration_sec": 30}},
    })
    return ProvisioningContext(campaign_id="campaign-1", deployment_id="deployment-1", campaign=spec)


def test_template_proposal_is_real_manifest_and_roundtrips():
    ctx = context()
    result = asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(ctx))
    assert result.status == ProvisioningStatus.PROPOSE
    assert check_manifests(ctx, result.compose_yaml) == compose_document(ctx)
    assert ProvisioningResult.model_validate_json(result.model_dump_json()) == result
    service = compose_document(ctx)["services"][result.service_name]
    assert service["image"] == "nginx:alpine"
    assert service["cpus"] == "0.5" and service["mem_limit"] == "256m"


@pytest.mark.parametrize("target", [
    {"type": "endpoint", "url": "http://quickpizza:3333"}, {"port": None},
    {"env": {"PASSWORD": "test"}}, {"image": "${IMAGE}"}, {"image": "bad image"},
    {"health_path": "//example.com"}, {"health_path": "http://example.com"},
])
def test_bad_context_returns_failure_before_generation(target):
    class MustNotRun:
        async def generate(self, ctx):
            pytest.fail("Invalid context reached generator")
    result = asyncio.run(ProvisioningAgent(MustNotRun()).propose(context(**target)))
    assert result.status == ProvisioningStatus.FAILED
    assert result.compose_yaml is None and result.reason


@pytest.mark.parametrize("change", [
    lambda doc, svc: doc["services"][svc].update(privileged=True),
    lambda doc, svc: doc["services"][svc].update(environment={"X": "Y"}),
    lambda doc, svc: doc["services"][svc].update(command=["sh"]),
    lambda doc, svc: doc["services"][svc].update(volumes=["/:/host"]),
    lambda doc, svc: doc["services"][svc].update(image="other:latest"),
    lambda doc, svc: doc["services"][svc].update(cpus="4.0"),
    lambda doc, svc: doc["services"].update(extra={"image": "other:latest"}),
    lambda doc, svc: doc["networks"]["atlas"].update(name="another-network"),
    lambda doc, svc: doc["services"][svc]["ports"][0].update(target=8080),
])
def test_manifest_allowlist_rejects_changes(change):
    ctx = context()
    doc = copy.deepcopy(compose_document(ctx))
    change(doc, deployment_names(ctx)[1])
    with pytest.raises(ValueError):
        check_manifests(ctx, yaml.safe_dump(doc))


@pytest.mark.parametrize("manifest", ["services: {}\nservices: {}", "x: &x [*x]", "!!python/object:bad {}", "[", "x" * 65537],
                         ids=["duplicate-keys", "alias", "unsafe-tag", "invalid-yaml", "oversized"])
def test_malformed_duplicate_alias_and_oversized_yaml(manifest):
    with pytest.raises(ValueError):
        check_manifests(context(), manifest)


def test_gemini_adapter_and_agent_check_output():
    ctx = context()
    class FakeLLM:
        async def extract(self, prompt):
            assert "nginx:alpine" in prompt
            return compose_document(ctx)
    result = asyncio.run(ProvisioningAgent(GeminiGenerator(FakeLLM())).propose(ctx))
    assert result.status == ProvisioningStatus.PROPOSE


def test_model_error_timeout_and_invalid_generation():
    class Slow:
        async def generate(self, ctx):
            await asyncio.sleep(10)
    class Broken:
        async def generate(self, ctx):
            raise RuntimeError("private upstream error")
    class Wrong:
        async def generate(self, ctx):
            return {"services": {}}
    for generator in (Slow(), Broken(), Wrong()):
        result = asyncio.run(ProvisioningAgent(generator, timeout_seconds=0.01).propose(context()))
        assert result.status == ProvisioningStatus.FAILED
        assert "private upstream error" not in result.reason


def test_status_and_resource_invariants():
    with pytest.raises(ValidationError):
        ProvisioningResult(campaign_id="c", deployment_id="d", status="PROPOSE")
    with pytest.raises(ValidationError):
        ProvisioningWorkerResult(campaign_id="c", deployment_id="d", status=DeploymentStatus.READY,
                                 project_name="p", service_name="s")
    for cpu in (0, -1, float("inf"), float("nan")):
        with pytest.raises(ValidationError):
            ServiceResources(cpu=cpu)


def test_structured_request_to_validated_provisioning_without_llm():
    class NoLLM:
        async def extract(self, prompt):
            pytest.fail("Structured requests should not call an LLM")
    request = CampaignRequest(request_id="r", user_id="u", session_id="s", spec={
        "target": {"type": "docker_image", "image": "nginx:alpine", "port": 80},
        "specs": [{"objective": {"type": "performance_characterization"},
                   "workload": {"method": "GET", "path": "/", "target_rps": 10}}],
    })
    result = asyncio.run(RequestUnderstandingAgent(NoLLM()).understand(request))
    validation = RequestValidator().validate("r", "u", result.specs, result.total_budget_usd)
    assert validation.status.value == "ACCEPTED"
    ctx = ProvisioningContext(campaign_id="c", deployment_id="d", campaign=validation.specs[0])
    assert asyncio.run(ProvisioningAgent(TemplateGenerator()).propose(ctx)).status.value == "PROPOSE"


@pytest.mark.parametrize("response", ["not json", "[]", "null", "{}"])
def test_gemini_bad_response_fails_without_template_fallback(monkeypatch, response):
    from types import SimpleNamespace
    from atlas_agents.request_understanding.agent import GeminiLLM
    calls = []
    async def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text=response)
    async def forbidden_template(*args):
        pytest.fail("Gemini failure must never fall back to template generation")
    monkeypatch.setattr(TemplateGenerator, "generate", forbidden_template)
    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    result = asyncio.run(ProvisioningAgent(GeminiGenerator(GeminiLLM(client=client))).propose(context()))
    assert result.status == ProvisioningStatus.FAILED and result.compose_yaml is None
    assert len(calls) == (1 if response == "{}" else 2)


def test_gemini_transient_error_recovers_and_receives_only_deployment_inputs():
    import json
    from types import SimpleNamespace
    from atlas_agents.request_understanding.agent import GeminiLLM
    ctx = context()
    ctx.campaign.workload.headers["Authorization"] = "test-only-private-workload-header"
    calls, delays = [], []
    class RateLimited(Exception):
        code = 429
    async def generate_content(**kwargs):
        prompt = kwargs["contents"]
        assert "test-only-private-workload-header" not in prompt
        inputs = json.loads(prompt.split("Deployment inputs (JSON data):\n", 1)[1])
        assert inputs["image"] == "nginx:alpine"
        assert "services" not in inputs  # Gemini receives inputs, not a completed Compose document.
        calls.append(kwargs)
        if len(calls) == 1:
            raise RateLimited()
        return SimpleNamespace(text=json.dumps(compose_document(ctx)))
    async def no_wait(delay):
        delays.append(delay)
    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    generator = GeminiGenerator(GeminiLLM(client=client, sleep=no_wait))
    result = asyncio.run(ProvisioningAgent(generator).propose(ctx))
    assert result.status == ProvisioningStatus.PROPOSE
    assert len(calls) == 2 and delays == [2]


def test_missing_gemini_credentials_fail_without_fallback(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    async def forbidden_template(*args):
        pytest.fail("Missing credentials must not switch to template mode")
    monkeypatch.setattr(TemplateGenerator, "generate", forbidden_template)
    result = asyncio.run(ProvisioningAgent().propose(context()))
    assert result.status == ProvisioningStatus.FAILED
    assert result.compose_yaml is None


def test_demo_uses_gemini_by_default(monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "scripts/demo_provisioning.py"
    spec = importlib.util.spec_from_file_location("demo_default_test", path)
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    captured = []
    async def capture(args):
        captured.append(args.generator)
        return 0
    monkeypatch.setattr(demo, "run", capture)
    monkeypatch.setattr(sys, "argv", ["demo_provisioning.py"])
    assert demo.main() == 0
    assert captured == ["gemini"]


@pytest.mark.parametrize("generator", ["template", "gemini"])
def test_uploaded_image_uses_same_deployment_reference_for_both_generators(generator):
    from atlas_contracts.compose import image_for_context
    ctx = context(image=None, upload={"kind": "image_tar", "path": "/uploads/trusted.tar", "sha256": "a" * 64})
    class Model:
        async def extract(self, prompt):
            assert image_for_context(ctx) in prompt
            assert "/uploads/trusted.tar" not in prompt
            return compose_document(ctx)
    agent = ProvisioningAgent(TemplateGenerator() if generator == "template" else GeminiGenerator(Model()))
    proposal = asyncio.run(agent.propose(ctx))
    assert proposal.status == ProvisioningStatus.PROPOSE
    doc = check_manifests(ctx, proposal.compose_yaml)
    assert doc["services"][proposal.service_name]["image"] == image_for_context(ctx)
    other = ctx.model_copy(update={"campaign_id": "different-campaign"})
    assert image_for_context(other) != image_for_context(ctx)
