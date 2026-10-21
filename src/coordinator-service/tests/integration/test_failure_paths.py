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
    assert (await client.get(f"{API}/{campaign_id}")).json()["failure"] is None
    rows = (await client.get(f"{API}/{campaign_id}/deployments")).json()
    assert all(row["reason"] is None for row in rows if row["status"] == "READY")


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


async def test_failed_cleanup_remains_pending_until_confirmed(client, runner, app):
    from atlas_contracts.provisioning import DeploymentStatus
    stubs = app.state.gateway.stubs
    original = stubs._delete_deployment
    stubs._delete_deployment = lambda body, params: stubs._worker_result(
        params["campaign_id"], params["deployment_id"], DeploymentStatus.FAILED, reason="Docker unavailable"
    )
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    record = await app.state.store.get(campaign_id)
    assert not record.round.deployment_cleaned and stubs.deployments
    assert "cleanup.done" not in await _types(client, campaign_id)
    # Exhaust ordinary retries: cleanup still stays pending, with a delay rather than a busy loop.
    for seconds in (30, 60, 90, 120):
        later = utcnow() + timedelta(seconds=seconds)
        runner.clock = runner.engine.clock = lambda: later
        await runner.run_until_idle()
    record = await app.state.store.get(campaign_id)
    assert record.phase.value == "CLEANING_UP" and record.next_run_at > later
    assert not record.round.deployment_cleaned
    stubs._delete_deployment = original
    later += timedelta(seconds=120)
    await runner.run_until_idle()
    assert not stubs.deployments
    assert "cleanup.done" in await _types(client, campaign_id)


async def test_lost_deploy_response_reuses_saved_identity_and_bundle(client, runner, app):
    stubs = app.state.gateway.stubs
    original = stubs._deploy
    lost = []
    def lose_first(body, params):
        result = original(body, params)
        if not lost:
            lost.append(body)
            raise ServiceCallError("deploy", "response lost", retryable=True)
        return result
    stubs._deploy = lose_first
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    record = await app.state.store.get(campaign_id)
    assert record.round.deployment_id == lost[0]["context"]["deployment_id"]
    assert record.round.authorized_provisioning == lost[0]
    assert record.round.deployment_created and not record.round.deployment_cleaned
    later = utcnow() + timedelta(seconds=30)
    runner.clock = runner.engine.clock = lambda: later
    await runner.run_until_idle()
    assert not stubs.deployments  # includes the deployment whose response was lost
    assert (await client.get(f"{API}/{campaign_id}")).json()["status"] == "FINISHED"


async def test_stop_after_authorization_never_submits_deployment(client, runner, app):
    campaign_id = await _approved_campaign(client, runner)
    for _ in range(10):
        await runner.tick()
        record = await app.state.store.get(campaign_id)
        if record.round and record.round.authorized_provisioning:
            break
    assert record.round.deployment_created
    assert "deploy" not in app.state.gateway.stubs.calls
    await client.post(f"{API}/{campaign_id}/stop", json={"reason": "stop before deployment"})
    await runner.run_until_idle()
    assert "deploy" not in app.state.gateway.stubs.calls
    assert (await client.get(f"{API}/{campaign_id}")).json()["status"] == "CANCELLED"


async def test_stop_during_deploy_cleans_up_after_stale_save(client, runner, app):
    campaign_id = await _approved_campaign(client, runner)
    original = app.state.gateway.call
    stopped = []
    async def call(name, *args, **kwargs):
        result = await original(name, *args, **kwargs)
        if name == "deploy" and not stopped:
            stopped.append(True)
            await client.post(f"{API}/{campaign_id}/stop", json={"reason": "stop during deployment"})
        return result
    app.state.gateway.call = call
    await runner.run_until_idle()
    assert stopped and not app.state.gateway.stubs.deployments
    assert (await client.get(f"{API}/{campaign_id}")).json()["status"] == "CANCELLED"


async def test_sweep_requires_successful_campaign_inventory(client, runner, app, monkeypatch):
    campaign_id = await _approved_campaign(client, runner)
    seen = []
    app.state.gateway.stubs._cleanup_orphans = lambda body, params: seen.append(body) or {"deleted": 0}
    await runner.sweep_orphans()
    assert campaign_id in seen[0]["active_campaign_ids"]
    async def unavailable():
        raise RuntimeError("database unavailable")
    monkeypatch.setattr(app.state.store, "list_campaigns", unavailable)
    import pytest
    with pytest.raises(RuntimeError, match="database unavailable"):
        await runner.sweep_orphans()
    assert len(seen) == 1


async def test_deployment_error_visible_after_cleanup_on_detail_group_and_deployment(client, runner, app):
    stubs = app.state.gateway.stubs
    original = stubs._deploy
    def failed_deploy(body, params):
        reply = original(body, params)
        return {**reply, "status":"FAILED", "reason":"Target did not become ready before the deadline", "service_endpoint":None, "host_endpoint":None}
    stubs._deploy = failed_deploy
    campaign_id = await _approved_campaign(client, runner)
    await runner.run_until_idle()
    detail = (await client.get(f"{API}/{campaign_id}")).json()
    assert detail["status"] != "ACTIVE", detail
    assert detail["failure"]["stage"] == "Service setup"
    assert "did not become ready" in detail["failure"]["reason"]
    rows = (await client.get(f"{API}/{campaign_id}/deployments")).json()
    assert rows[-1]["worker"]["status"] == "DELETED"
    assert "did not become ready" in rows[-1]["reason"]
    group = (await client.get(f"{API}/{campaign_id}/group")).json()
    assert group["items"][0]["campaign"]["failure"] == detail["failure"]
    assert stubs.deployments == {}
