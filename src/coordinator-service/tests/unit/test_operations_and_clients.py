"""Operation catalog, gateway and HTTP client behavior."""

import json

import httpx
import pytest

from atlas_coordinator import messages as m
from atlas_coordinator.clients.gateway import ContractError, ServiceGateway
from atlas_coordinator.clients.http import HttpServiceClient, ServiceCallError
from atlas_coordinator.clients.stubs import DEFAULT_SPEC, StubServices
from atlas_coordinator.config import Settings
from atlas_coordinator.operations import OPERATIONS, get_operation


def test_every_operation_has_a_stub():
    for name in OPERATIONS:
        assert hasattr(StubServices, f"_{name}"), f"add a stub for {name} in clients/stubs.py"


def test_unknown_operation_names_the_file_to_edit():
    with pytest.raises(KeyError, match="operations.py"):
        get_operation("does_not_exist")


def _gateway(handler, **settings) -> ServiceGateway:
    config = Settings(stub_services="", _env_file=None, **settings)
    transport = httpx.MockTransport(handler)
    clients = {
        name: HttpServiceClient(f"http://{name}", transport=transport, backoff_seconds=0)
        for name in ("agents", "harness")
    }
    return ServiceGateway(config, http_clients=clients)


async def test_gateway_sends_route_headers_and_parses_reply():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(path=request.url.path, headers=dict(request.headers), body=json.loads(request.content))
        return httpx.Response(200, json={"status": "APPROVED", "authorized_plan": {"run_id": "r1"}, "new_field": 1})

    gateway = _gateway(handler)
    request = m.PolicyRequest(experiment_id="e1", attempt=2, experiment_spec={}, campaign_spec={})
    reply = await gateway.call("policy_decision", request, campaign_id="c1")

    assert seen["path"] == "/internal/v1/policy/decisions"
    assert seen["headers"]["x-campaign-id"] == "c1"
    assert seen["headers"]["idempotency-key"] == "e1:2"
    assert reply.status == "APPROVED"
    assert reply.model_extra["new_field"] == 1  # unknown reply fields are kept, not rejected


def _planning_context(**budget) -> m.PlanningContext:
    remaining = {"experiments": 5, "runtime_seconds": 600, "cost_usd": 1.5, **budget}
    return m.PlanningContext(
        campaign_id="c1",
        campaign_spec=m.CampaignSpec.model_validate(DEFAULT_SPEC),
        iteration=2,
        remaining_budget=m.RemainingBudget(**remaining),
    )


async def test_planning_uses_lareinas_contract_and_carries_a_token_allowance():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(headers=dict(request.headers), body=json.loads(request.content))
        stop = {"type": "STOP", "reason": "OBJECTIVE_REACHED", "justification": {"rationale": "interval narrow"}}
        return httpx.Response(200, json=stop)

    reply = await _gateway(handler).call("planning", _planning_context(), campaign_id="c1", token_allowance=123)
    assert isinstance(reply, m.StopResult) and reply.reason == "OBJECTIVE_REACHED"
    assert seen["headers"]["x-token-allowance"] == "123"
    assert seen["headers"]["idempotency-key"] == "c1:2"  # campaign_id:iteration, so a retried call plans once
    assert set(seen["body"]) == {"campaign_id", "campaign_spec", "iteration", "remaining_budget", "history"}


async def test_planning_replies_must_match_the_contract_even_when_lenient():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"type": "PROPOSE", "proposal": {"load": {"rate_rps": 99.5}}})

    with pytest.raises(ContractError):
        await _gateway(handler).call("planning", _planning_context(), campaign_id="c1")


def test_planning_budget_must_be_whole_numbers():
    with pytest.raises(ValueError):
        _planning_context(runtime_seconds=599.5)


async def test_path_parameters_and_get_requests():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/internal/v1/deployments/c1/d1"
        return httpx.Response(200, json={"campaign_id": "c1", "deployment_id": "d1", "status": "DEPLOYING"})

    params = {"campaign_id": "c1", "deployment_id": "d1"}
    reply = await _gateway(handler).call("get_deployment", campaign_id="c1", path_params=params)
    assert reply.status == m.DeploymentStatus.DEPLOYING


async def test_transient_errors_are_retried_then_raised():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503, json={"error": "busy"})

    with pytest.raises(ServiceCallError) as info:
        await _gateway(handler).call("get_run", campaign_id="c1", path_params={"run_id": "x"})
    assert info.value.retryable and len(calls) == get_operation("get_run").retries + 1


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError])
async def test_gateway_retries_transport_failure_with_the_same_idempotency_key(error):
    requests = []

    def handler(request):
        requests.append((request.headers["idempotency-key"], request.content))
        if len(requests) == 1:
            raise error("temporary failure", request=request)
        return httpx.Response(200, json={"status": "APPROVED", "authorized_plan": {"run_id": "r1"}})

    gateway = _gateway(handler)
    try:
        request = m.PolicyRequest(experiment_id="e1", attempt=2, experiment_spec={}, campaign_spec={})
        reply = await gateway.call("policy_decision", request, campaign_id="c1")
    finally:
        await gateway.aclose()

    assert reply.status == "APPROVED"
    first, second = requests
    assert first == second
    assert first[0] == "e1:2"


async def test_client_errors_are_not_retried():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(422, json={"detail": "bad"})

    with pytest.raises(ServiceCallError) as info:
        await _gateway(handler).call("get_run", campaign_id="c1", path_params={"run_id": "x"})
    assert not info.value.retryable and info.value.status == 422 and len(calls) == 1


async def test_mismatched_reply_passes_through_unless_strict():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"something": "else"})  # missing the required "status"

    lenient = await _gateway(handler).call(
        "policy_decision", {"experiment_id": "e", "experiment_spec": {}, "campaign_spec": {}}, campaign_id="c1"
    )
    assert lenient.model_extra["something"] == "else"
    with pytest.raises(ContractError):
        await _gateway(handler, strict_contracts=True).call(
            "policy_decision", {"experiment_id": "e", "experiment_spec": {}, "campaign_spec": {}}, campaign_id="c1"
        )
