"""Background workflow loop: claim a campaign, run one step, save it (docs/design/coordinator.md §4).

Runs inside the coordinator-service container next to the API (never inside a request handler). Several replicas
can run it at once; leases and row_version keep each campaign on one worker at a time.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import timedelta

from atlas_coordinator.clients.http import ServiceCallError
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import DocumentStore, StaleRecord, Store
from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.engine import Engine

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

    async def tick(self) -> bool:
        """Advance one claimable campaign by one step. Returns False when nothing was ready."""
        now = self.clock()
        record = await self.store.claim_next(self.settings.worker_id, now, self.settings.lease_seconds)
        if record is None:
            return False
        version = record.row_version
        if record.id in self._unsynced:  # the planner's history must not miss the last step
            await self._sync(record)
        try:
            record, events = await self.engine.step(record)
            record.transient_failures = 0
        except ServiceCallError as exc:
            record, events = await self._on_error(record.id, exc, transient=exc.retryable)
        except Exception as exc:  # noqa: BLE001 - any other failure ends the campaign cleanly
            log.exception("campaign %s: step failed", record.id)
            record, events = await self._on_error(record.id, exc, transient=False)
        if record is None:
            return True
        record.lease_owner = record.lease_expires_at = None
        try:
            saved = await self.store.save(record, expected_version=version)
            if events:
                await self.store.append_events(record.id, events)
        except StaleRecord:  # changed by the API meanwhile (approval, stop): drop this step, it will be re-run
            await self.store.release(record.id, self.settings.worker_id)
            return True
        await self._sync(saved)
        return True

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
        return self.engine.fail(fresh, exc)

    async def run_until_idle(self, max_steps: int = 1000) -> int:
        """Run steps until no campaign is ready (tests and scripts)."""
        steps = 0
        while steps < max_steps and await self.tick():
            steps += 1
        return steps

    async def run_forever(self) -> None:
        log.info("workflow runner %s started", self.settings.worker_id)
        while not self._stopping.is_set():
            try:
                progressed = await self.tick()
            except Exception:  # noqa: BLE001 - keep the loop alive
                log.exception("workflow tick failed")
                progressed = False
            if not progressed:
                try:
                    await asyncio.wait_for(self._stopping.wait(), timeout=self.settings.poll_interval_seconds)
                except asyncio.TimeoutError:
                    pass

    def start(self) -> None:
        if self._task is None:
            self._stopping.clear()
            self._task = asyncio.create_task(self.run_forever(), name="workflow-runner")

    async def stop(self) -> None:
        if self._task is not None:
            self._stopping.set()
            await self._task
            self._task = None
