"""Concurrent scheduling, lease isolation, and shutdown on both storage backends."""

import asyncio
from collections import Counter

from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase


async def wait_until(predicate):
    async with asyncio.timeout(5):
        while not await predicate():
            await asyncio.sleep(0.01)


async def test_slow_campaign_does_not_block_others_or_slot_reuse(app, runner, monkeypatch):
    store = app.state.store
    records = [await store.create(CampaignRecord(owner_id="dev-user")) for _ in range(5)]
    slow_id = records[0].id
    release = asyncio.Event()
    started = asyncio.Event()
    calls = Counter()
    active = set()
    peak = 0
    runner.settings.workflow_concurrency = 2
    runner.settings.poll_interval_seconds = 0.01
    runner.settings.lease_seconds = 0.3

    async def step(record):
        nonlocal peak
        assert record.id not in active
        active.add(record.id)
        calls[record.id] += 1
        peak = max(peak, len(active))
        try:
            if record.id == slow_id:
                started.set()
                await release.wait()
            else:
                await started.wait()
            record.phase = Phase.DONE
            return record, [{"type": "test.finished"}]
        finally:
            active.remove(record.id)

    monkeypatch.setattr(runner.engine, "step", step)
    runner.start()
    try:
        await asyncio.wait_for(started.wait(), 5)

        async def other_campaigns_finished():
            return all([(await store.get(r.id)).phase == Phase.DONE for r in records[1:]])

        # Queued campaigns finish while the first slot is still blocked.
        await wait_until(other_campaigns_finished)
        await asyncio.sleep(0.4)  # also exercise lease renewal past its original expiry
        assert (await store.get(slow_id)).phase != Phase.DONE
        assert calls[slow_id] == 1
        assert peak == 2
        stop = asyncio.create_task(runner.stop())
        await asyncio.sleep(0.02)
        assert not stop.done()  # shutdown drains the in-flight operation
        release.set()
        await asyncio.wait_for(stop, 5)
        assert calls == Counter({r.id: 1 for r in records})
        for record in records:
            saved = await store.get(record.id)
            assert saved.phase == Phase.DONE
            assert saved.lease_owner is None
            assert len(await store.events_after(record.id)) == 1
    finally:
        release.set()
        await runner.stop()


async def test_one_worker_error_does_not_stop_other_campaigns(app, runner, monkeypatch):
    store = app.state.store
    bad, good = [await store.create(CampaignRecord(owner_id="dev-user")) for _ in range(2)]
    runner.settings.workflow_concurrency = 2
    runner.settings.poll_interval_seconds = 0.01
    original = runner.engine.step
    failed = False

    async def step(record):
        nonlocal failed
        if record.id == bad.id and not failed:
            failed = True
            raise RuntimeError("one campaign failed")
        if record.id == good.id:
            record.phase = Phase.DONE
            return record, []
        return await original(record)

    monkeypatch.setattr(runner.engine, "step", step)
    runner.start()
    try:
        async def finished():
            return all([(await store.get(r.id)).phase == Phase.DONE for r in (bad, good)])
        await wait_until(finished)
        assert (await store.get(bad.id)).last_error == "RuntimeError: one campaign failed"
        assert (await store.get(good.id)).last_error is None
    finally:
        await runner.stop()


async def test_campaign_remains_leased_until_evidence_is_mirrored(app, runner, monkeypatch):
    store = app.state.store
    record = await store.create(CampaignRecord(owner_id="dev-user"))
    entered, release = asyncio.Event(), asyncio.Event()
    runner.settings.workflow_concurrency = 2
    runner.settings.poll_interval_seconds = 0.01
    calls = 0

    async def step(record):
        nonlocal calls
        calls += 1
        record.phase = Phase.VALIDATING if calls == 1 else Phase.DONE
        return record, []

    original_sync = runner.documents.sync

    async def sync(record):
        if calls == 1:
            entered.set()
            await release.wait()
        await original_sync(record)

    monkeypatch.setattr(runner.engine, "step", step)
    monkeypatch.setattr(runner.documents, "sync", sync)
    runner.start()
    try:
        await asyncio.wait_for(entered.wait(), 5)
        await asyncio.sleep(0.05)
        assert calls == 1
        assert (await store.get(record.id)).lease_owner is not None
        release.set()

        async def done():
            return (await store.get(record.id)).phase == Phase.DONE
        await wait_until(done)
    finally:
        release.set()
        await runner.stop()
