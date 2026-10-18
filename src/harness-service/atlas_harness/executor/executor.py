"""Persistent, single-process owner for the local experiment executor.

All instances using a runtime/artifact store must share this registry directory.
Only one owner may hold it at a time. This is not a distributed job queue.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import tempfile
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from atlas_contracts.execution import (
    CancellationReceipt, ExecutionHandle, ExecutionInput, ExecutionRecord,
    ExecutionStatus, RawExecutionResults, TERMINAL_STATUSES,
)
from .k6.runtime import K6Runtime, RuntimeSettings

logger = logging.getLogger(__name__)


class ExecutionNotFinished(RuntimeError):
    pass


class Runtime(Protocol):
    async def run(self, request: ExecutionInput) -> ExecutionRecord: ...
    def read_record(self, request: ExecutionInput) -> ExecutionRecord | None: ...
    def needs_recovery(self, request: ExecutionInput) -> bool: ...
    async def recover(self, request: ExecutionInput) -> ExecutionRecord: ...


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_digest: str
    record: ExecutionRecord
    cancellation_reason: str | None = None
    cancellation_requested_at: datetime | None = None


def _now():
    return datetime.now(timezone.utc)


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


class ExperimentExecutor:
    def __init__(
        self, *, verify_execution: Callable[[ExecutionInput], Awaitable[None]],
        state_dir: Path | str = Path("runtime-artifacts/executor"),
        runtime: Runtime | None = None, verification_timeout_seconds: float = 10,
    ):
        """verify_execution must raise on invalid authorization or deployment.

        It is a read-only check of existing authorization/reservations, not a
        reservation allocator. It is called at submit and again just before run.
        There is deliberately no allow-all default or boolean 'approved' input.
        """
        if not math.isfinite(verification_timeout_seconds) or verification_timeout_seconds <= 0:
            raise ValueError("verification timeout must be finite and positive")
        self.root = Path(state_dir).resolve()
        self.runtime = runtime or K6Runtime(RuntimeSettings(state_dir=self.root / "runs"))
        self.verify_execution = verify_execution
        self.verification_timeout_seconds = verification_timeout_seconds
        self._gate = asyncio.Lock()
        self._owner = None
        self._started = False
        self._closing = False
        self._tasks: dict[str, asyncio.Task] = {}
        self._begun: dict[str, asyncio.Event] = {}

    async def __aenter__(self) -> "ExperimentExecutor":
        await self.start()
        return self

    async def __aexit__(self, *exc):
        await self.close()

    def _path(self, run_id):
        return self.root / "records" / (_digest(run_id) + ".json")

    def _load(self, run_id):
        path = self._path(run_id)
        if not path.exists():
            raise KeyError(f"Unknown execution run: {run_id}")
        entry = _Entry.model_validate_json(path.read_text(encoding="utf-8"))
        if entry.record.request.run_id != run_id:
            raise ValueError("Registry run identity mismatch")
        return entry

    def _save(self, entry):
        path = self._path(entry.record.request.run_id)
        fd, pending = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(entry.model_dump_json(indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(pending, path)
        finally:
            if os.path.exists(pending):
                os.unlink(pending)

    def _entries(self):
        return [_Entry.model_validate_json(path.read_text(encoding="utf-8"))
                for path in (self.root / "records").glob("*.json")]

    async def start(self) -> None:
        async with self._gate:
            if self._started:
                return
            if self._closing:
                raise RuntimeError("Executor is closed")
            (self.root / "records").mkdir(parents=True, exist_ok=True, mode=0o700)
            owner = (self.root / ".owner.lock").open("a")
            try:
                fcntl.flock(owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                owner.close()
                raise RuntimeError("Another Executor owns this state directory") from None
            try:
                # A previous process may have died after creating a container.
                # Reconcile before accepting submissions; never replay old load.
                for entry in self._entries():
                    if (entry.record.status not in TERMINAL_STATUSES
                            or self.runtime.needs_recovery(entry.record.request)):
                        recovered = await self.runtime.recover(entry.record.request)
                        if recovered.request != entry.record.request or recovered.status not in TERMINAL_STATUSES:
                            raise RuntimeError("Runtime did not reconcile an interrupted execution")
                        entry.record = recovered
                        self._save(entry)
            except BaseException:
                owner.close()
                raise
            self._owner = owner
            self._started = True

    def _require_started(self):
        if not self._started:
            raise RuntimeError("Start the Executor or use 'async with' first")

    async def _verify(self, request):
        result = await asyncio.wait_for(
            self.verify_execution(request.model_copy(deep=True)), self.verification_timeout_seconds,
        )
        if result is not None:
            raise PermissionError("Verification must return None on success or raise on denial")

    async def submit(self, request: ExecutionInput, idempotency_key: str) -> ExecutionHandle:
        await self.start()
        request = ExecutionInput.model_validate_json(request.model_dump_json())
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("A nonempty idempotency key is required")
        key = _digest([request.campaign_id, idempotency_key])
        async with self._gate:
            if self._closing:
                raise RuntimeError("Executor is closing")
            for entry in self._entries():
                if entry.idempotency_digest == key or entry.record.request.run_id == request.run_id:
                    if (entry.idempotency_digest != key
                            or _digest(entry.record.request.model_dump(mode="json"))
                            != _digest(request.model_dump(mode="json"))):
                        raise ValueError("Idempotency key or run_id already belongs to another submission")
                    return self._handle(entry.record.request)
            if self.runtime.read_record(request) is not None:
                raise ValueError("Runtime already holds this run outside the Executor registry")
            await self._verify(request)
            entry = _Entry(idempotency_digest=key, record=ExecutionRecord(
                request=request, status=ExecutionStatus.SUBMITTED, created_at=_now(),
            ))
            self._save(entry)
            self._begun[request.run_id] = asyncio.Event()
            self._tasks[request.run_id] = asyncio.create_task(self._drive(request.run_id))
            self._tasks[request.run_id].add_done_callback(
                lambda task, run_id=request.run_id: self._observe_task(run_id, task),
            )
            return self._handle(request)

    def _observe_task(self, run_id, task):
        if not task.cancelled() and task.exception() is not None:
            logger.error("Executor task failed (%s); reconciliation required", type(task.exception()).__name__)
        elif not task.cancelled():
            self._tasks.pop(run_id, None)
            self._begun.pop(run_id, None)

    @staticmethod
    def _handle(request):
        return ExecutionHandle(campaign_id=request.campaign_id, experiment_id=request.experiment_id,
                               run_id=request.run_id)

    async def _drive(self, run_id):
        self._begun[run_id].set()
        entry = self._load(run_id)
        try:
            await self._verify(entry.record.request)
            record = await self.runtime.run(entry.record.request)
            if record.request != entry.record.request or record.status not in TERMINAL_STATUSES:
                raise RuntimeError("Runtime returned a mismatched or unfinished record")
        except asyncio.CancelledError:
            record = self.runtime.read_record(entry.record.request)
            if record is not None and record.status not in TERMINAL_STATUSES:
                # Normally the runtime has already cleaned up before raising.
                record = await self.runtime.recover(entry.record.request)
            if record is None:
                record = entry.record.model_copy(update={
                    "status": ExecutionStatus.CANCELLED, "finished_at": _now(),
                    "reason": "Cancelled before runtime launch",
                    "result": RawExecutionResults(aborted_by="TASK_CANCELLED"),
                })
        except Exception as exc:
            record = self.runtime.read_record(entry.record.request)
            if record is not None and record.status not in TERMINAL_STATUSES:
                record = await self.runtime.recover(entry.record.request)
            if record is None:
                record = entry.record.model_copy(update={
                    "status": ExecutionStatus.FAILED, "finished_at": _now(),
                    "reason": f"Execution could not complete ({type(exc).__name__})",
                    "result": RawExecutionResults(),
                })
        # Reload to preserve a cancellation request written while run() awaited.
        entry = self._load(run_id)
        entry.record = ExecutionRecord.model_validate_json(record.model_dump_json())
        self._save(entry)

    def get_record(self, run_id: str) -> ExecutionRecord:
        self._require_started()
        entry = self._load(run_id)
        if entry.record.status not in TERMINAL_STATUSES:
            current = self.runtime.read_record(entry.record.request)
            if current is not None:
                if current.request != entry.record.request:
                    raise ValueError("Runtime record identity mismatch")
                entry.record = current
        return entry.record.model_copy(deep=True)

    def get_status(self, run_id: str) -> ExecutionStatus:
        return self.get_record(run_id).status

    def get_result(self, run_id: str) -> RawExecutionResults:
        record = self.get_record(run_id)
        if record.status not in TERMINAL_STATUSES:
            raise ExecutionNotFinished("Execution is not finished")
        if record.result is None:
            raise ExecutionNotFinished("Execution has no available result")
        return record.result

    async def wait(self, run_id: str) -> ExecutionRecord:
        self._require_started()
        self._load(run_id)
        task = self._tasks.get(run_id)
        if task is not None:
            await asyncio.shield(task)  # cancelling a poller does not cancel load
        return self.get_record(run_id)

    async def cancel(self, run_id: str, reason: str = "User requested cancellation") -> CancellationReceipt:
        self._require_started()
        if not reason.strip():
            raise ValueError("Cancellation reason is required")
        entry = self._load(run_id)
        if entry.cancellation_requested_at is None:
            entry.cancellation_requested_at = _now()
            entry.cancellation_reason = reason
            self._save(entry)
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            # Let _drive install its cancellation handler before cancelling it.
            await self._begun[run_id].wait()
            if not task.done() and not task.cancelling():
                task.cancel()
            await asyncio.shield(task)
        return CancellationReceipt(run_id=run_id, status=self.get_status(run_id),
                                   requested_at=entry.cancellation_requested_at)

    async def close(self) -> None:
        async with self._gate:
            self._closing = True
            if not self._started:
                return
        # Cancel and await all managed work before releasing the host lock.
        for run_id, task in list(self._tasks.items()):
            if not task.done():
                try:
                    await self.cancel(run_id, "Executor shutdown")
                except Exception:
                    # Reconcile failed cleanup below before releasing ownership.
                    pass
        for entry in self._entries():
            if (entry.record.status not in TERMINAL_STATUSES
                    or self.runtime.needs_recovery(entry.record.request)):
                record = await self.runtime.recover(entry.record.request)
                if record.request != entry.record.request or record.status not in TERMINAL_STATUSES:
                    raise RuntimeError("Runtime did not reconcile execution during shutdown")
                entry.record = record
                self._save(entry)
        if self._owner is not None:
            self._owner.close()
            self._owner = None
        self._started = False
