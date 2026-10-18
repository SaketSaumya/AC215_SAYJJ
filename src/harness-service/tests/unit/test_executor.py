import asyncio
from datetime import datetime, timezone
import json

import pytest

from atlas_contracts.execution import ExecutionRecord, ExecutionStatus, RawExecutionResults
from atlas_harness.executor.executor import ExperimentExecutor, ExecutionNotFinished


class ControlledRuntime:
    def __init__(self, immediate=False):
        self.immediate = immediate
        self.started = asyncio.Event()
        self.finish = asyncio.Event()
        self.records = {}
        self.calls = []
        self.recovered = []
        self.dirty = set()

    async def run(self, request):
        self.calls.append(request)
        now = datetime.now(timezone.utc)
        record = ExecutionRecord(request=request, status=ExecutionStatus.RUNNING, created_at=now, started_at=now)
        self.records[request.run_id] = record
        self.started.set()
        try:
            if not self.immediate:
                await self.finish.wait()
        except asyncio.CancelledError:
            self.records[request.run_id] = record.model_copy(update={
                "status": ExecutionStatus.CANCELLED, "finished_at": datetime.now(timezone.utc),
                "reason": "Cancelled", "result": RawExecutionResults(aborted_by="TASK_CANCELLED"),
            })
            raise
        record = record.model_copy(update={
            "status": ExecutionStatus.SUCCEEDED, "finished_at": datetime.now(timezone.utc),
            "result": RawExecutionResults(exit_code=0),
        })
        self.records[request.run_id] = record
        return record

    def read_record(self, request):
        return self.records.get(request.run_id)

    def needs_recovery(self, request):
        return request.run_id in self.dirty

    async def recover(self, request):
        self.recovered.append(request.run_id)
        record = self.records[request.run_id].model_copy(update={
            "status": ExecutionStatus.FAILED, "finished_at": datetime.now(timezone.utc),
            "reason": "Process restarted; cleaned up without rerunning",
            "result": RawExecutionResults(aborted_by="PROCESS_RESTART"),
        })
        self.records[request.run_id] = record
        self.dirty.discard(request.run_id)
        return record


async def allowed(request):
    return None


def test_concurrent_duplicate_submission_runs_once(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime()
        checks = []

        async def verify(request):
            checks.append(request.run_id)

        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=verify) as executor:
            first, duplicate = await asyncio.gather(
                executor.submit(execution_input, "key"), executor.submit(execution_input, "key"),
            )
            assert first == duplicate
            await runtime.started.wait()
            assert executor.get_status(first.run_id) == ExecutionStatus.RUNNING
            with pytest.raises(ExecutionNotFinished):
                executor.get_result(first.run_id)
            runtime.finish.set()
            assert (await executor.wait(first.run_id)).status == ExecutionStatus.SUCCEEDED
            assert executor.get_result(first.run_id).exit_code == 0
            assert len(runtime.calls) == 1
            assert len(checks) == 2  # one admission check, one launch check
            assert await executor.submit(execution_input, "key") == first
            assert len(runtime.calls) == 1

    asyncio.run(scenario())


def test_changed_payload_or_key_cannot_reuse_run(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime(immediate=True)
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as executor:
            await executor.submit(execution_input, "key")
            await executor.wait(execution_input.run_id)
            data = execution_input.model_dump()
            data["experiment_spec"]["load"]["duration_seconds"] = 30
            changed = type(execution_input).model_validate(data)
            with pytest.raises(ValueError, match="already belongs"):
                await executor.submit(changed, "key")
            with pytest.raises(ValueError, match="already belongs"):
                await executor.submit(execution_input, "different-key")
            data = execution_input.model_dump()
            data["run_id"] = "another-run"
            with pytest.raises(ValueError, match="already belongs"):
                await executor.submit(type(execution_input).model_validate(data), "key")
            assert len(runtime.calls) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("launch_denied", [False, True])
def test_verification_failure_never_launches(tmp_path, execution_input, launch_denied):
    async def scenario():
        runtime = ControlledRuntime()
        checks = []

        async def verify(request):
            checks.append(True)
            if not launch_denied or len(checks) == 2:
                raise PermissionError("Not authorized or deployment is stale")

        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=verify) as executor:
            if launch_denied:
                handle = await executor.submit(execution_input, "key")
                assert (await executor.wait(handle.run_id)).status == ExecutionStatus.FAILED
            else:
                with pytest.raises(PermissionError):
                    await executor.submit(execution_input, "key")
                assert list((tmp_path / "records").glob("*.json")) == []
            assert runtime.calls == []

    asyncio.run(scenario())


def test_immediate_cancel_is_idempotent_and_does_not_lose_record(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime()
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as executor:
            handle = await executor.submit(execution_input, "key")
            first = await executor.cancel(handle.run_id, "Stop this run")
            second = await executor.cancel(handle.run_id, "Repeated stop")
            assert first == second
            assert first.status == ExecutionStatus.CANCELLED
            entry = json.loads(next((tmp_path / "records").glob("*.json")).read_text())
            assert entry["cancellation_reason"] == "Stop this run"
            assert executor.get_result(handle.run_id).aborted_by == "TASK_CANCELLED"

    asyncio.run(scenario())


def test_cancel_running_waits_for_runtime_cleanup(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime()
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as executor:
            handle = await executor.submit(execution_input, "key")
            await runtime.started.wait()
            receipt = await executor.cancel(handle.run_id)
            assert receipt.status == ExecutionStatus.CANCELLED
            assert runtime.read_record(execution_input).status == ExecutionStatus.CANCELLED

    asyncio.run(scenario())


def test_cancelling_waiter_does_not_cancel_load(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime()
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as executor:
            handle = await executor.submit(execution_input, "key")
            await runtime.started.wait()
            poller = asyncio.create_task(executor.wait(handle.run_id))
            await asyncio.sleep(0)
            poller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await poller
            assert runtime.records[handle.run_id].status == ExecutionStatus.RUNNING
            runtime.finish.set()
            assert (await executor.wait(handle.run_id)).status == ExecutionStatus.SUCCEEDED

    asyncio.run(scenario())


def test_restart_reads_completed_result_without_replay(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime(immediate=True)
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as first:
            handle = await first.submit(execution_input, "key")
            await first.wait(handle.run_id)
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as restarted:
            assert restarted.get_status(handle.run_id) == ExecutionStatus.SUCCEEDED
            assert restarted.get_result(handle.run_id).exit_code == 0
            assert await restarted.submit(execution_input, "key") == handle
            assert len(runtime.calls) == 1

    asyncio.run(scenario())


def test_interrupted_snapshot_is_recovered_without_replay(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime()
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as first:
            handle = await first.submit(execution_input, "key")
            await runtime.started.wait()
            path = next((tmp_path / "records").glob("*.json"))
            registry_snapshot = path.read_text()
            running_snapshot = runtime.records[handle.run_id]
        # Restore persisted state as it would look after an abrupt process exit.
        # No live background task survives this test's simulated restart.
        path.write_text(registry_snapshot)
        runtime.records[handle.run_id] = running_snapshot
        runtime.dirty.add(handle.run_id)
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as restarted:
            assert restarted.get_status(handle.run_id) == ExecutionStatus.FAILED
            assert restarted.get_result(handle.run_id).aborted_by == "PROCESS_RESTART"
            assert runtime.recovered == [handle.run_id]
            assert await restarted.submit(execution_input, "key") == handle
            assert len(runtime.calls) == 1

    asyncio.run(scenario())


def test_owner_lock_prevents_two_executors(tmp_path):
    async def scenario():
        first = ExperimentExecutor(state_dir=tmp_path, runtime=ControlledRuntime(), verify_execution=allowed)
        second = ExperimentExecutor(state_dir=tmp_path, runtime=ControlledRuntime(), verify_execution=allowed)
        await first.start()
        try:
            with pytest.raises(RuntimeError, match="Another Executor"):
                await second.start()
        finally:
            await first.close()
        await second.start()
        await second.close()

    asyncio.run(scenario())


def test_shutdown_cancels_active_work_and_releases_lock(tmp_path, execution_input):
    async def scenario():
        runtime = ControlledRuntime()
        executor = ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed)
        await executor.submit(execution_input, "key")
        await runtime.started.wait()
        await executor.close()
        assert runtime.records[execution_input.run_id].status == ExecutionStatus.CANCELLED
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=allowed) as restarted:
            assert restarted.get_status(execution_input.run_id) == ExecutionStatus.CANCELLED

    asyncio.run(scenario())


def test_false_verifier_is_denied_instead_of_treated_as_success(tmp_path, execution_input):
    async def scenario():
        async def denied(request):
            return False

        runtime = ControlledRuntime()
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=denied) as executor:
            with pytest.raises(PermissionError):
                await executor.submit(execution_input, "key")
            assert runtime.calls == []

    asyncio.run(scenario())


def test_verifier_cannot_mutate_submitted_request(tmp_path, execution_input):
    async def scenario():
        async def mutate_copy(request):
            request.campaign_spec.workload.headers["X-Changed"] = "unexpected"

        runtime = ControlledRuntime(immediate=True)
        async with ExperimentExecutor(state_dir=tmp_path, runtime=runtime, verify_execution=mutate_copy) as executor:
            handle = await executor.submit(execution_input, "key")
            record = await executor.wait(handle.run_id)
            assert record.request.campaign_spec.workload.headers == {}
            assert runtime.calls[0].campaign_spec.workload.headers == {}

    asyncio.run(scenario())
