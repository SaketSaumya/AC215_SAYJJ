import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from atlas_contracts.provisioning import DeploymentStatus


@pytest.fixture
def demo():
    path = Path(__file__).resolve().parents[4] / "scripts" / "demo_execution.py"
    spec = importlib.util.spec_from_file_location("demo_execution", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_raw_sample_check_excludes_warmup_and_failed_requests(demo, tmp_path):
    path = tmp_path / "metrics.json"
    samples = [{"type": "Metric", "metric": "http_reqs"}]
    for phase, status, value in [("warmup", "200", 3), ("measurement", "200", 2),
                                  ("measurement", "500", 1)]:
        samples.append({"type": "Point", "metric": "http_reqs",
                        "data": {"value": value, "tags": {"phase": phase, "status": status}}})
    path.write_text("\n".join(json.dumps(sample) for sample in samples))
    phases, successful = demo.count_requests(str(path))
    assert phases == {"warmup": 3, "measurement": 3}
    assert successful == 2


@pytest.mark.parametrize("failure", ["runtime", "readiness"])
def test_target_cleanup_runs_after_failed_execution(demo, tmp_path, monkeypatch, execution_input, failure):
    cleaned = []
    started = []

    class FakeCLI:
        async def run(self, args, timeout):
            return "[]"

    class FakeWorker:
        def __init__(self, settings):
            pass

        def authorize(self, context, proposal):
            self.context = context
            return context

        async def deploy(self, context):
            deployment = execution_input.deployment.model_dump()
            deployment.update(campaign_id=context.campaign_id, deployment_id=context.deployment_id)
            if failure == "readiness":
                deployment.update(status="FAILED", reason="not ready", service_endpoint=None, host_endpoint=None)
            return type(execution_input.deployment).model_validate(deployment)

        async def cleanup(self, campaign_id, deployment_id):
            cleaned.append((campaign_id, deployment_id))
            return SimpleNamespace(status=DeploymentStatus.DELETED)

    class FakeRuntime:
        def __init__(self, settings):
            pass

        async def run(self, request):
            started.append(request)
            raise RuntimeError("simulated launch failure")

        def read_record(self, request):
            return None

        def needs_recovery(self, request):
            return False

        async def recover(self, request):
            raise AssertionError("No runtime work was launched")

    async def verified(*args):
        pass

    monkeypatch.setattr(demo, "DockerCLI", FakeCLI)
    monkeypatch.setattr(demo, "ProvisioningWorker", FakeWorker)
    monkeypatch.setattr(demo, "K6Runtime", FakeRuntime)
    monkeypatch.setattr(demo, "verify_target", verified)
    assert asyncio.run(demo.run(tmp_path)) == 1
    assert len(cleaned) == 1
    if failure == "runtime":
        assert started[0].campaign_id == cleaned[0][0]
        assert started[0].deployment.deployment_id == cleaned[0][1]
        assert started[0].experiment_spec.load.rate_rps == 5
    else:
        assert started == []
