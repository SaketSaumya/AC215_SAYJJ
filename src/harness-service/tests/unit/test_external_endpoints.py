import asyncio

import pytest

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.execution import ExecutionInput
from atlas_contracts.experiment import ExperimentSpec
from atlas_contracts.provisioning import ProvisioningContext
from atlas_harness.executor.k6.targets import check_endpoint_run
from atlas_harness.provisioning_worker.external import ExternalEndpoints

SPEC = {
    "target": {"type": "endpoint", "url": "HTTP://QuickPizza:3333/", "health_path": "/health"},
    "objective": {"type": "performance_characterization"},
    "workload": {"method": "GET", "path": "/", "target_rps": 10},
    "constraints": {"budget": {"max_experiments": 1, "max_total_runtime_sec": 60, "max_cost_usd": 1},
                    "execution": {"max_rps": 100, "max_concurrency": 10, "max_experiment_duration_sec": 30}},
}


def context(url="HTTP://QuickPizza:3333/"):
    spec = {**SPEC, "target": {**SPEC["target"], "url": url}}
    return ProvisioningContext(campaign_id="c", deployment_id="d", campaign=CampaignSpec.model_validate(spec))


def registry(tmp_path, allowed=("http://quickpizza:3333",), healthy=True):
    probes = []

    async def probe(endpoint, path, timeout):
        probes.append(endpoint + (path or ""))
        return healthy

    return ExternalEndpoints(tmp_path, lambda: allowed, probe, attempts=2), probes


def test_allowlisted_healthy_endpoint_is_registered_ready_and_forgotten_at_cleanup(tmp_path):
    endpoints, probes = registry(tmp_path)
    result = asyncio.run(endpoints.register(context()))
    assert result.status.value == "READY" and result.backend == "external"
    assert result.service_endpoint == "http://quickpizza:3333" and probes == ["http://quickpizza:3333/health"]
    assert asyncio.run(endpoints.register(context())) == result and len(probes) == 1  # idempotent
    assert endpoints.get_status("c", "d") == result
    deleted = endpoints.cleanup("c", "d")
    assert deleted.status.value == "DELETED" and deleted.service_endpoint is None
    assert endpoints.cleanup("unknown", "d") is None


def test_endpoint_off_the_allowlist_is_never_probed(tmp_path):
    endpoints, probes = registry(tmp_path, allowed=("http://other:1",))
    result = asyncio.run(endpoints.register(context()))
    assert result.status.value == "FAILED" and "allowlist" in result.reason and probes == []


def test_unhealthy_endpoint_fails_after_retries(tmp_path, monkeypatch):
    async def no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    endpoints, probes = registry(tmp_path, healthy=False)
    result = asyncio.run(endpoints.register(context()))
    assert result.status.value == "FAILED" and "health check" in result.reason and len(probes) == 2


def test_run_check_requires_the_registered_endpoint(tmp_path):
    endpoints, _ = registry(tmp_path)
    ready = asyncio.run(endpoints.register(context()))
    experiment = ExperimentSpec.model_validate({
        "hypothesis": "handles 10 rps",
        "load": {"rate_rps": 10, "duration_seconds": 10, "warmup_seconds": 0, "pre_allocated_vus": 1, "max_vus": 2},
    })
    request = ExecutionInput(campaign_id="c", experiment_id="e", run_id="r",
                             campaign_spec=context().campaign, experiment_spec=experiment, deployment=ready)
    check_endpoint_run(request)
    other = request.model_copy(update={"campaign_spec": context("http://elsewhere:1").campaign})
    with pytest.raises(ValueError, match="differs"):
        check_endpoint_run(other)
