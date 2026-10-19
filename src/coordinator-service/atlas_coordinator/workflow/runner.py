"""Background workflow loop: claim a campaign, run one step, save it (docs/design/coordinator.md §4).

Runs inside the coordinator-service container next to the API (never inside a request handler). Several replicas
can run it at once; leases and row_version keep each campaign on one worker at a time.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta

from atlas_coordinator import messages as m
from atlas_coordinator.clients.http import ServiceCallError
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import DocumentStore, StaleRecord, Store
from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.engine import Engine
from atlas_coordinator.workflow.phases import Phase

log = logging.getLogger(__name__)

MAX_TRANSIENT_FAILURES = 3


class WorkflowRunner:
    def __init__(
        self,
        store: Store,
        engine: Engine,
        settings: Settings,
        clock: Callable = utcnow,
        documents: DocumentStore | None = None,
    ) -> None:
        self.store, self.engine, self.settings, self.clock = store, engine, settings, clock
        self.documents = documents
        self._unsynced: set[str] = set()  # campaigns whose evidence-store mirror failed; retried on the next claim
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    async def tick(self, worker_id: str | None = None) -> bool:
        """Advance one claimable campaign by one step. Returns False when nothing was ready."""
        worker_id = worker_id or self.settings.worker_id
        now = self.clock()
        record = await self.store.claim_next(worker_id, now, self.settings.lease_seconds)
        if record is None:
            return False
        version = record.row_version
        if record.id in self._unsynced:  # the planner's history must not miss the last step
            await self._sync(record)
        try:
            record, events = await self._step_with_lease(record, worker_id)
            record.transient_failures = 0
        except StaleRecord:
            await self.store.release(record.id, worker_id)
            return True
        except ServiceCallError as exc:
            record, events = await self._on_error(record.id, exc, transient=exc.retryable)
        except Exception as exc:  # noqa: BLE001 - any other failure ends the campaign cleanly
            log.exception("campaign %s: step failed", record.id)
            record, events = await self._on_error(record.id, exc, transient=False)
        if record is None:
            return True
        # Keep ownership until events and the evidence mirror are saved. Another slot
        # must not advance this campaign using incomplete history.
        record.lease_expires_at = self.clock() + timedelta(seconds=self.settings.lease_seconds)
        try:
            saved = await self.store.save(record, expected_version=version)
            if events:
                await self.store.append_events(record.id, events)
        except StaleRecord:  # changed by the API meanwhile (approval, stop): drop this step, it will be re-run
            await self.store.release(record.id, worker_id)
            return True
        try:
            await self._sync(saved)
        finally:
            await self.store.release(record.id, worker_id)
        return True

    async def _step_with_lease(self, record, worker_id):
        async def heartbeat():
            while True:
                await asyncio.sleep(self.settings.lease_seconds / 3)
                renewed = await self.store.renew(
                    record.id, worker_id, record.row_version, self.clock(), self.settings.lease_seconds
                )
                if not renewed:
                    raise StaleRecord(record.id)

        step = asyncio.create_task(self.engine.step(record))
        lease = asyncio.create_task(heartbeat())
        try:
            done, _ = await asyncio.wait({step, lease}, return_when=asyncio.FIRST_COMPLETED)
            if lease in done:
                await lease  # ownership lost or storage unavailable: cancel this step
            return await step
        finally:
            step.cancel()
            lease.cancel()
            await asyncio.gather(step, lease, return_exceptions=True)

    async def sweep_orphans(self):
        # Never send an empty fallback inventory on a database error.
        records = await self.store.list_campaigns()
        active = [record.id for record in records if record.phase != Phase.DONE]
        reply = await self.engine.gateway.call(
            "cleanup_orphans", m.OrphanCleanupRequest(active_campaign_ids=active), campaign_id="maintenance"
        )
        if reply.deleted or reply.failed:
            log.info("orphan cleanup: deleted=%s failed=%s", reply.deleted, reply.failed)
        return reply

    async def _sync(self, record) -> None:
        """Mirror the saved campaign into the evidence store (MongoDB). Failures are retried on the next claim."""
        if self.documents is None:
            return
        try:
            await self.documents.sync(record)
            self._unsynced.discard(record.id)
        except Exception:  # noqa: BLE001 - the campaign state is safe in the Store; only the mirror is behind
            log.exception("campaign %s: evidence store sync failed; will retry", record.id)
            self._unsynced.add(record.id)

    async def _on_error(self, campaign_id: str, exc: Exception, *, transient: bool):
        fresh = await self.store.get(campaign_id)  # discard the partial step
        if fresh is None:
            return None, []
        if transient and fresh.transient_failures < MAX_TRANSIENT_FAILURES:
            fresh.transient_failures += 1
            fresh.last_error = str(exc)
            fresh.next_run_at = self.clock() + timedelta(seconds=2**fresh.transient_failures)
            event = {
                "type": "step.retry",
                "level": "warning",
                "message": str(exc),
                "data": {"attempt": fresh.transient_failures},
            }
            return fresh, [event]
        record, events = self.engine.fail(fresh, exc)
        if isinstance(exc, ServiceCallError) and exc.operation == "delete_deployment":
            # Failed deletion must never become success or spin in a tight loop after retry exhaustion.
            record.next_run_at = self.clock() + timedelta(seconds=60)
        return record, events

    async def run_until_idle(self, max_steps: int = 1000) -> int:
        """Run steps until no campaign is ready (tests and scripts)."""
        steps = 0
        while steps < max_steps and await self.tick():
            steps += 1
        return steps

    async def _wait_for_stop(self, timeout: float) -> None:
        try:
            await asyncio.wait_for(self._stopping.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

    async def _run_worker(self, worker_id: str) -> None:
        while not self._stopping.is_set():
            try:
                progressed = await self.tick(worker_id)
            except Exception:  # noqa: BLE001 - one failed campaign must not stop a slot
                log.exception("workflow tick failed: %s", worker_id)
                progressed = False
            if not progressed:
                await self._wait_for_stop(self.settings.poll_interval_seconds)

    async def _run_maintenance(self) -> None:
        while not self._stopping.is_set():
            try:
                await self.sweep_orphans()
            except Exception:
                log.exception("orphan sweep failed; retrying next interval")
            await self._wait_for_stop(60)

    async def run_forever(self) -> None:
        log.info("workflow runner %s started with %s concurrent campaign slots",
                 self.settings.worker_id, self.settings.workflow_concurrency)
        # Independent loops refill free slots immediately; no batch waits for its
        # slowest campaign. Each slot has its own lease identity.
        tasks = [asyncio.create_task(self._run_worker(f"{self.settings.worker_id}/slot-{i}"))
                 for i in range(self.settings.workflow_concurrency)]
        tasks.append(asyncio.create_task(self._run_maintenance()))
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    def start(self) -> None:
        if self._task is None:
            self._stopping.clear()
            self._task = asyncio.create_task(self.run_forever(), name="workflow-runner")

    async def stop(self) -> None:
        if self._task is not None:
            self._stopping.set()
            await self._task
            self._task = None
