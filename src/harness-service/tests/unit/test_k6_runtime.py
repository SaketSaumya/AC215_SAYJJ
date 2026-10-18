import asyncio
import json
from pathlib import Path
import sys

import pytest

from atlas_contracts.execution import ExecutionRecord, ExecutionStatus
from atlas_harness.executor.k6.runtime import CommandResult, DockerCLI, K6Runtime, RuntimeSettings


CID = "a" * 64


class FakeDocker:
    def __init__(self, mode="success"):
        self.mode = mode
        self.calls = []
        self.exists = False
        self.running = False
        self.waiting = asyncio.Event()

    async def run(self, args, timeout, *, stdout_path=None, stderr_path=None):
        self.calls.append(args)
        if args[0] == "create":
            mount = args[args.index("--mount") + 1]
            self.directory = Path(mount.split("src=", 1)[1].split(",dst=", 1)[0])
            self.exists = True
            if self.mode == "create_timeout":
                raise TimeoutError
            return CommandResult(0, CID)
        if args[0] == "start":
            self.running = True
            return CommandResult(0)
        if args[0] == "wait":
            self.waiting.set()
            if self.mode == "cancel":
                await asyncio.Event().wait()
            if self.mode == "timeout":
                raise TimeoutError
            self.running = False
            if self.mode != "missing_artifacts":
                (self.directory / "summary.json").write_text('{"metrics": {}}')
                (self.directory / "metrics.json").write_text('{"type": "Point"}\n')
            return CommandResult(0, "23" if self.mode == "failed" else "0")
        if args[0] == "ps":
            return CommandResult(0, CID if self.exists else "")
        if args[0] == "inspect":
            return CommandResult(0, "true" if self.running else "false")
        if args[0] == "kill":
            self.running = False
            return CommandResult(0)
        if args[0] == "logs":
            stdout_path.write_text("k6 output")
            stderr_path.write_text("k6 warning")
            return CommandResult(1 if self.mode == "logs_failure" else 0)
        if args[0] == "rm":
            if self.mode != "cleanup_failure":
                self.exists = False
            return CommandResult(1 if self.mode == "cleanup_failure" else 0)
        raise AssertionError(f"Unexpected command: {args[0]}")


def setup(tmp_path, mode="success"):
    docker = FakeDocker(mode)
    runtime = K6Runtime(RuntimeSettings(state_dir=tmp_path), runner=docker)
    return runtime, docker


def test_run_writes_results_and_removes_only_generator(tmp_path, execution_input):
    runtime, docker = setup(tmp_path)
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == ExecutionStatus.SUCCEEDED
    assert record.result.exit_code == 0
    assert record.container_id == CID
    assert not docker.exists
    assert Path(record.result.artifacts.stdout).read_text() == "k6 output"
    assert Path(record.result.artifacts.raw_metrics).is_file()
    assert Path(record.result.artifacts.script).is_file()
    operation = json.loads(next(tmp_path.glob("*/operation.json")).read_text())
    assert operation["container_name"].startswith("atlas-k6-")
    assert operation["ownership_label"].startswith("atlas.execution=")
    saved = next(tmp_path.glob("*/record.json"))
    assert ExecutionRecord.model_validate_json(saved.read_text()) == record
    create = docker.calls[0]
    assert create[create.index("--network") + 1] == "atlas-local"
    assert create[create.index("--pull") + 1] == "never"
    assert "--summary-export" in create and "--out" in create
    assert docker.calls[-1] == ["rm", "--force", CID]
    calls_before = len(docker.calls)
    with pytest.raises(FileExistsError):
        asyncio.run(runtime.run(execution_input))
    assert len(docker.calls) == calls_before


@pytest.mark.parametrize("mode,status,code", [
    ("failed", ExecutionStatus.FAILED, 23),
    ("timeout", ExecutionStatus.TIMED_OUT, None),
    ("create_timeout", ExecutionStatus.TIMED_OUT, None),
    ("missing_artifacts", ExecutionStatus.FAILED, 0),
    ("logs_failure", ExecutionStatus.FAILED, 0),
    ("cleanup_failure", ExecutionStatus.FAILED, 0),
])
def test_failures_are_recorded_and_cleanup_attempted(tmp_path, execution_input, mode, status, code):
    runtime, docker = setup(tmp_path, mode)
    record = asyncio.run(runtime.run(execution_input))
    assert record.status == status
    assert record.result.exit_code == code
    assert record.reason
    assert docker.calls[-1] == ["rm", "--force", CID]
    if mode == "timeout":
        assert ["kill", CID] in docker.calls
        assert record.result.aborted_by == "TIMEOUT"


def test_cancellation_cleans_up_and_preserves_record(tmp_path, execution_input):
    runtime, docker = setup(tmp_path, "cancel")

    async def scenario():
        task = asyncio.create_task(runtime.run(execution_input))
        await docker.waiting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert not docker.exists
    assert ["kill", CID] in docker.calls
    record = json.loads(next(tmp_path.glob("*/record.json")).read_text())
    assert record["status"] == "CANCELLED"
    assert record["result"]["aborted_by"] == "TASK_CANCELLED"


def test_oversized_workload_is_rejected_before_docker(tmp_path, execution_input):
    runtime, docker = setup(tmp_path)
    data = execution_input.model_dump()
    data["experiment_spec"]["load"]["rate_rps"] = 999
    request = type(execution_input).model_validate(data)
    with pytest.raises(ValueError, match="Rate exceeds"):
        asyncio.run(runtime.run(request))
    assert docker.calls == []
    assert list(tmp_path.iterdir()) == []


def test_foreign_endpoint_is_rejected_before_docker(tmp_path, execution_input):
    runtime, docker = setup(tmp_path)
    data = execution_input.model_dump()
    data["deployment"]["service_endpoint"] = "http://another-target:80"
    with pytest.raises(ValueError, match="Deployment endpoint differs"):
        asyncio.run(runtime.run(type(execution_input).model_validate(data)))
    assert docker.calls == []


def test_cli_timeout_kills_launcher_process(tmp_path, monkeypatch):
    original = asyncio.create_subprocess_exec
    processes = []

    async def fake_docker(*args, **kwargs):
        process = await original(sys.executable, "-c", "import time; time.sleep(30)", **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_docker)

    async def scenario():
        with pytest.raises(TimeoutError):
            await DockerCLI().run(["wait", CID], 0.05)
        assert processes[0].returncode is not None

    asyncio.run(scenario())


def test_recovery_cleans_interrupted_container_without_launch(tmp_path, execution_input):
    runtime, docker = setup(tmp_path)
    directory = runtime.record_directory(execution_input)
    directory.mkdir()
    token = "b" * 32
    (directory / "operation.json").write_text(json.dumps({
        "container_name": "atlas-k6-" + token,
        "ownership_label": "atlas.execution=" + token,
        "image": "grafana/k6:1.0.0",
    }))
    docker.exists = docker.running = True
    record = asyncio.run(runtime.recover(execution_input))
    assert record.status == ExecutionStatus.FAILED
    assert record.result.aborted_by == "PROCESS_RESTART"
    assert ["kill", CID] in docker.calls
    assert ["rm", "--force", CID] in docker.calls
    assert not any(call[0] in {"create", "start"} for call in docker.calls)
    assert not runtime.needs_recovery(execution_input)


def test_completed_recovery_reads_record_without_docker(tmp_path, execution_input):
    runtime, docker = setup(tmp_path)
    original = asyncio.run(runtime.run(execution_input))
    docker.calls.clear()
    assert asyncio.run(runtime.recover(execution_input)) == original
    assert docker.calls == []


def test_recovery_failure_is_not_reported_as_cleaned(tmp_path, execution_input):
    runtime, docker = setup(tmp_path, "cleanup_failure")
    original = asyncio.run(runtime.run(execution_input))
    assert original.status == ExecutionStatus.FAILED
    assert runtime.needs_recovery(execution_input)
    with pytest.raises(RuntimeError):
        asyncio.run(runtime.recover(execution_input))
    assert runtime.needs_recovery(execution_input)


def test_recovery_rejects_forged_ownership_before_docker(tmp_path, execution_input):
    runtime, docker = setup(tmp_path)
    directory = runtime.record_directory(execution_input)
    directory.mkdir()
    (directory / "operation.json").write_text(json.dumps({
        "container_name": "somebody-elses-container", "ownership_label": "wrong",
    }))
    with pytest.raises(ValueError, match="recovery container"):
        asyncio.run(runtime.recover(execution_input))
    assert docker.calls == []
