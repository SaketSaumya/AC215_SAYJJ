"""Failure paths from workflow.md §5, using stub overrides (the same way you can try new reply shapes)."""

from datetime import timedelta

from atlas_coordinator.clients.http import ServiceCallError
from atlas_coordinator.util import utcnow

API = "/api/v1/campaigns"


async def _approved_campaign(client, runner) -> str:
    response = await client.post(API, json={"intent": "capacity of quickpizza"})
    campaign_id = response.json()["id"]
    await runner.run_until_idle()
    version = (await client.get(f"{API}/{campaign_id}")).json()["spec_version"]
    await client.post(f"{API}/{campaign_id}/approve", json={"spec_version": version})
    return campaign_id


async def _types(client, campaign_id) -> list[str]:
    return [e["type"] for e in (await client.get(f"{API}/{campaign_id}/events")).json()["items"]]


async def test_policy_rejection_replans(client, runner, app):
    stubs = app.state.gateway.stubs
    original, calls = stubs._policy_decision, []

    def reject_first(body, params):
        calls.append(1)
        if len(calls) == 1:
            return {"status": "REJECTED", "reason": "too aggressive", "violations": ["execution.max_rps"]}
        return original(body, params)

    stubs._policy_decision = reject_first
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    types = await _types(client, campaign_id)
    assert "policy.rejected" in types and "campaign.finished" in types
    assert stubs.calls.count("planning") >= 2


async def test_provisioning_failure_is_retried_with_a_new_deployment(client, runner, app):
    stubs = app.state.gateway.stubs
    original, calls = stubs._provisioning, []

    def fail_first(body, params):
        calls.append(body["deployment_id"])
        if len(calls) == 1:
            return {
                "campaign_id": body["campaign_id"],
                "deployment_id": body["deployment_id"],
                "status": "FAILED",
                "reason": "INVALID_MANIFESTS: bad selector",
            }
        return original(body, params)

    stubs._provisioning = fail_first
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    assert "provisioning.failed" in await _types(client, campaign_id)
    assert calls[0] != calls[1]  # the retry uses a fresh deployment_id
    assert (await client.get(f"{API}/{campaign_id}")).json()["status"] == "FINISHED"


async def test_transient_errors_back_off_then_continue(client, runner, app):
    stubs = app.state.gateway.stubs
    original, calls = stubs._get_run, []

    def flaky(body, params):
        calls.append(1)
        if len(calls) == 1:
            raise ServiceCallError("get_run", "HTTP 503", status=503, retryable=True)
        return original(body, params)

    stubs._get_run = flaky
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()  # stops while the campaign waits out its backoff
    assert "step.retry" in await _types(client, campaign_id)
    assert (await client.get(f"{API}/{campaign_id}")).json()["status"] == "ACTIVE"

    later = utcnow() + timedelta(seconds=30)
    runner.clock = runner.engine.clock = lambda: later
    await runner.run_until_idle()
    assert (await client.get(f"{API}/{campaign_id}")).json()["status"] == "FINISHED"


async def test_unexpected_error_cleans_up_and_fails_the_campaign(client, runner, app):
    stubs = app.state.gateway.stubs

    def broken(body, params):
        raise RuntimeError("analysis crashed")

    stubs._analysis = broken
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    detail = (await client.get(f"{API}/{campaign_id}")).json()
    assert detail["status"] == "FAILED" and detail["stop_reason"] == "FAILURE"
    assert "analysis crashed" in detail["last_error"]
    assert stubs.deployments == {}


async def test_extra_reply_fields_are_kept(client, runner, app):
    stubs = app.state.gateway.stubs
    original = stubs._analysis
    stubs._analysis = lambda body, params: {**original(body, params), "confidence_note": "new field from agents"}
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    feedback = (await client.get(f"{API}/{campaign_id}/feedback")).json()
    assert feedback[0]["confidence_note"] == "new field from agents"
