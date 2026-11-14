"""Storage behaviour: restart survival, concurrent claims, optimistic concurrency, seeded data, evidence documents.

Tests marked `database` need PostgreSQL + MongoDB (see conftest.py); the others run on both backends.
"""

import asyncio

import httpx
import pytest

from atlas_coordinator.api.app import create_app
from atlas_coordinator.store.base import StaleRecord
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase

API = "/api/v1/campaigns"

# PostgreSQL + MongoDB only (the other tests in this file run on both backends)
database_only = pytest.mark.parametrize(
    "backend", [pytest.param("database", marks=pytest.mark.database)], indirect=True
)


async def _finished_campaign(client, runner) -> str:
    campaign_id = (await client.post(API, json={"intent": "Find the capacity of quickpizza"})).json()["id"]
    await runner.run_until_idle()
    version = (await client.get(f"{API}/{campaign_id}")).json()["spec_version"]
    await client.post(f"{API}/{campaign_id}/approve", json={"spec_version": version})
    await runner.run_until_idle()
    return campaign_id


async def test_history_endpoint_is_what_the_planner_reads(client, runner):
    campaign_id = await _finished_campaign(client, runner)
    history = (await client.get(f"{API}/{campaign_id}/history")).json()
    experiments = (await client.get(f"{API}/{campaign_id}/experiments")).json()
    assert [h["experiment_id"] for h in history] == [x["id"] for x in experiments]
    rates = [h["offered_rps"] for h in history]
    assert rates == [100, 200, 400, 300, 350, 325]  # each rate follows from the history before it
    assert [h["slo_passed"] for h in history] == [True, True, False, True, False, False]


async def test_policy_rejections_reach_the_planner_history(client, runner, app):
    stubs = app.state.gateway.stubs
    original, calls, seen = stubs._policy_decision, [], []
    planning = stubs._planning

    def reject_first(body, params):
        calls.append(1)
        if len(calls) == 1:
            return {
                "status": "REJECTED",
                "reason": "rate too high for the shared generator",
                "violations": ["run_slot"],
            }
        return original(body, params)

    def spy(body, params):
        seen.append(body)
        return planning(body, params)

    stubs._policy_decision, stubs._planning = reject_first, spy
    await _finished_campaign(client, runner)
    replan = seen[1]["history"]  # the second planning call, after the rejection
    assert replan[0]["status"] == "REJECTED" and replan[0]["rejection"] == "rate too high for the shared generator"


async def test_stale_saves_are_rejected(app):
    store = app.state.store
    record = await store.create(CampaignRecord(owner_id="dev-user"))
    first = await store.get(record.id)
    second = await store.get(record.id)
    first.title = "first"
    await store.save(first, expected_version=first.row_version)
    second.title = "second"
    with pytest.raises(StaleRecord):
        await store.save(second, expected_version=second.row_version)
    assert (await store.get(record.id)).title == "first"


async def test_targets_and_flags_come_from_the_store(client, app):
    targets = (await client.get("/api/v1/targets")).json()["items"]
    assert targets[0]["id"] == "quickpizza" and targets[0]["target"]["port"] == 3333
    assert await app.state.store.get_flag("launches_enabled") is True


@database_only
async def test_campaign_survives_a_coordinator_restart(settings, client, runner, app):
    campaign_id = await _finished_campaign(client, runner)
    before = (await client.get(f"{API}/{campaign_id}/events")).json()["items"]

    restarted = create_app(settings)  # a new coordinator process: new pools, same databases
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=restarted), base_url="http://test") as second:
        detail = (await second.get(f"{API}/{campaign_id}")).json()
        assert detail["status"] == "FINISHED" and detail["estimate"]["capacity"]["relative_width"] <= 0.10
        assert (await second.get(f"{API}/{campaign_id}/report")).status_code == 200
        assert (await second.get(f"{API}/{campaign_id}/events")).json()["items"] == before
        assert len((await second.get(f"{API}/{campaign_id}/history")).json()) == 6
        assert [c["id"] for c in (await second.get(API)).json()["items"]] == [campaign_id]
    await restarted.state.store.close()
    await restarted.state.documents.close()

    db = app.state.documents.db  # what the evidence store holds
    assert await db.experiments.count_documents({"campaign_id": campaign_id}) == 6
    assert await db.reports.count_documents({"_id": campaign_id}) == 1
    assert await db.deployments.count_documents({"campaign_id": campaign_id}) == 6
    assert await db.planning_results.count_documents({"campaign_id": campaign_id}) == 6


@database_only
async def test_two_coordinators_never_claim_the_same_campaign(settings, app):
    from atlas_coordinator.store.postgres import PostgresStore
    from atlas_coordinator.util import utcnow

    record = CampaignRecord(owner_id="dev-user", phase=Phase.UNDERSTANDING)
    await app.state.store.create(record)
    one, two = PostgresStore(settings.postgres_url), PostgresStore(settings.postgres_url)
    claims = await asyncio.gather(one.claim_next("w1", utcnow(), 60), two.claim_next("w2", utcnow(), 60))
    assert sum(claim is not None for claim in claims) == 1
    winner = next(claim for claim in claims if claim is not None)
    assert winner.lease_owner in ("w1", "w2")
    assert await one.claim_next("w3", utcnow(), 60) is None  # leased: nobody else gets it
    await one.close()
    await two.close()


@database_only
async def test_users_are_recorded_on_sign_in(settings, client, app):
    from sqlalchemy import select

    from atlas_persistence.schema import users

    await client.post("/api/v1/auth/dev-login", json={"email": "remi@atlas.local"}, headers={"X-Dev-User": "remi"})
    async with app.state.store.engine.connect() as conn:
        row = (await conn.execute(select(users).where(users.c.id == "remi"))).first()
    assert row.email == "remi@atlas.local"


async def test_lease_renewal_protects_long_step_and_cancels_on_changed_record(app, runner, monkeypatch):
    from datetime import timedelta
    from atlas_coordinator.util import utcnow
    store = app.state.store
    record = await store.create(CampaignRecord(owner_id="dev-user"))
    runner.settings.lease_seconds = 0.6
    started = asyncio.Event()
    cancelled = asyncio.Event()
    async def slow_step(record):
        started.set()
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.set()
    monkeypatch.setattr(runner.engine, "step", slow_step)
    task = asyncio.create_task(runner.tick())
    try:
        await asyncio.wait_for(started.wait(), 2)
        await asyncio.sleep(0.9)  # longer than the original lease
        assert await store.claim_next("other-worker", utcnow(), 1) is None
        current = await store.get(record.id)
        current.stop_requested_at = utcnow()
        await store.save(current, expected_version=current.row_version)
        await asyncio.wait_for(task, 2)
        assert cancelled.is_set()
        assert (await store.get(record.id)).stop_requested_at is not None
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_lease_cannot_be_renewed_by_another_owner_or_after_expiry(app):
    from datetime import timedelta
    from atlas_coordinator.util import utcnow
    store = app.state.store
    record = await store.create(CampaignRecord(owner_id="dev-user"))
    now = utcnow()
    claimed = await store.claim_next("first", now, 1)
    assert not await store.renew(record.id, "other", claimed.row_version, now, 1)
    assert not await store.renew(record.id, "first", claimed.row_version, now + timedelta(seconds=2), 1)
    assert await store.renew(record.id, "first", claimed.row_version, now, 1)


async def test_expired_claimant_cannot_overwrite_new_claim(app):
    from datetime import timedelta
    from atlas_coordinator.util import utcnow
    store = app.state.store
    await store.create(CampaignRecord(owner_id="dev-user"))
    now = utcnow()
    first = await store.claim_next("first", now, 1)
    second = await store.claim_next("second", now + timedelta(seconds=2), 1)
    assert second.id == first.id and second.row_version > first.row_version
    with pytest.raises(StaleRecord):
        await store.save(first, expected_version=first.row_version)
    assert (await store.get(second.id)).lease_owner == "second"


async def _experiment_documents(app, campaign_id: str) -> list[dict]:
    """The stored experiment documents of one campaign, from whichever evidence store the test runs on."""
    documents = app.state.documents
    if hasattr(documents, "collections"):  # in memory
        found = [d for d in documents.collections["experiments"].values() if d["campaign_id"] == campaign_id]
    else:  # MongoDB
        found = await documents.db["experiments"].find({"campaign_id": campaign_id}).to_list(None)
    return sorted(found, key=lambda d: d["iteration"])


async def test_cloud_artifact_references_reach_both_stores(client, runner, app):
    """On Kubernetes the Executor reports gs:// copies of a run's files and the Result Processor repeats them in
    the evidence. Both must reach the campaign record and the experiment document, and planning history must be
    unaffected."""
    stubs = app.state.gateway.stubs
    get_run, process_evidence, forwarded = stubs._get_run, stubs._process_evidence, []

    def run_with_bucket_copies(body, params):
        reply = get_run(body, params)
        prefix = f"gs://atlas-artifacts/campaigns/c/runs/{params['run_id']}/0123abcd"
        reply["result"]["remote_artifacts"] = {
            "script": None,
            "summary": f"{prefix}/summary.json",
            "raw_metrics": f"{prefix}/metrics.json.gz",
            "stdout": f"{prefix}/stdout.log",
            "stderr": None,
        }
        return reply

    def evidence_naming_the_copies(body, params):
        remote = body["execution_result"]["result"]["remote_artifacts"]  # the Coordinator passed them on
        forwarded.append(remote["raw_metrics"])
        return {**process_evidence(body, params), "artifacts": {k: v for k, v in remote.items() if v}}

    stubs._get_run, stubs._process_evidence = run_with_bucket_copies, evidence_naming_the_copies
    campaign_id = await _finished_campaign(client, runner)

    # Campaign record (PostgreSQL in database mode), through the public API.
    experiments = (await client.get(f"{API}/{campaign_id}/experiments")).json()
    assert len(experiments) == len(forwarded) == 6
    for experiment, raw in zip(experiments, forwarded):
        run_id = experiment["run_ids"][-1]
        assert raw == f"gs://atlas-artifacts/campaigns/c/runs/{run_id}/0123abcd/metrics.json.gz"
        assert experiment["runs"][-1]["result"]["remote_artifacts"]["raw_metrics"] == raw
        assert experiment["evidence"]["artifacts"] == {
            "summary": raw.replace("metrics.json.gz", "summary.json"),
            "raw_metrics": raw,
            "stdout": raw.replace("metrics.json.gz", "stdout.log"),
        }
        run = (await client.get(f"{API}/{campaign_id}/runs/{run_id}")).json()
        assert run["result"]["remote_artifacts"]["raw_metrics"] == run["evidence"]["artifacts"]["raw_metrics"] == raw

    # Evidence store (MongoDB in database mode): what agents and later tools read.
    stored = await _experiment_documents(app, campaign_id)
    assert [d["_id"] for d in stored] == [x["id"] for x in experiments]
    assert [d["evidence"]["artifacts"]["raw_metrics"] for d in stored] == forwarded
    assert [d["runs"][-1]["result"]["remote_artifacts"]["raw_metrics"] for d in stored] == forwarded

    # The extra fields change nothing the planner sees.
    history = (await client.get(f"{API}/{campaign_id}/history")).json()
    assert [h["offered_rps"] for h in history] == [100, 200, 400, 300, 350, 325]
    assert [h["slo_passed"] for h in history] == [True, True, False, True, False, False]
