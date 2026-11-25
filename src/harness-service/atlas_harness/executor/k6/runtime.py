"""Single-host k6 runner. Internal primitive, not an authorization boundary.

The caller must authorize the exact workload and verify the worker deployment
before invoking run(). Submit/status/cancel and host ownership live in the
ExperimentExecutor. Recovery helpers here require that exclusive host ownership;
distributed admission and independent crash supervision are not implemented.
"""

import asyncio
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
from typing import Protocol
import uuid
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from atlas_contracts.campaign import TargetType
from atlas_contracts.execution import (
    ExecutionArtifacts, ExecutionInput, ExecutionRecord, ExecutionStatus, RawExecutionResults,
)
from .flow_script import flow_environment
from .renderer import render_script
from .targets import check_endpoint_run


@dataclass(frozen=True)
class CommandResult:
    code: int
    stdout: str = ""


class CommandRunner(Protocol):
    async def run(self, args: list[str], timeout: float, *,
                  stdout_path: Path | None = None, stderr_path: Path | None = None) -> CommandResult: ...


class DockerCLI:
    async def run(self, args, timeout, *, stdout_path=None, stderr_path=None):
        with ExitStack() as stack:
            stdout = stack.enter_context(stdout_path.open("wb")) if stdout_path else asyncio.subprocess.PIPE
            stderr = stack.enter_context(stderr_path.open("wb")) if stderr_path else asyncio.subprocess.DEVNULL
            process = await asyncio.create_subprocess_exec(
                "docker", *args, stdout=stdout, stderr=stderr, start_new_session=True,
            )
            try:
                output, _ = await asyncio.wait_for(process.communicate(), timeout)
            except (TimeoutError, asyncio.CancelledError):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.communicate()
                raise
        return CommandResult(process.returncode, (output or b"").decode(errors="replace").strip())


class RuntimeSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    state_dir: Path = Path("runtime-artifacts/execution")
    image: str = Field(default="grafana/k6:1.0.0", min_length=1)
    cpu: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    memory_mb: int = Field(default=512, gt=0, strict=True)
    command_timeout_seconds: float = Field(default=15, gt=0, allow_inf_nan=False)
    overhead_seconds: float = Field(default=30, gt=0, allow_inf_nan=False)


def _now():
    return datetime.now(timezone.utc)


def _write_record(path: Path, record: ExecutionRecord):
    pending = path.with_suffix(".pending")
    pending.write_text(record.model_dump_json(indent=2), encoding="utf-8")
    pending.replace(path)


class K6Runtime:
    def __init__(self, settings: RuntimeSettings | None = None, runner: CommandRunner | None = None):
        self.settings = settings or RuntimeSettings()
        self.runner = runner or DockerCLI()

    def record_directory(self, request: ExecutionInput) -> Path:
        key = hashlib.sha256(json.dumps([
            request.campaign_id, request.experiment_id, request.run_id,
        ]).encode()).hexdigest()
        return self.settings.state_dir.resolve() / key

    def read_record(self, request: ExecutionInput) -> ExecutionRecord | None:
        path = self.record_directory(request) / "record.json"
        if not path.exists():
            return None
        record = ExecutionRecord.model_validate_json(path.read_text(encoding="utf-8"))
        if record.request != request:
            raise ValueError("Stored execution does not match the submitted request")
        return record

    def needs_recovery(self, request: ExecutionInput) -> bool:
        operation = self.record_directory(request) / "operation.json"
        if not operation.exists():
            return False
        return not json.loads(operation.read_text(encoding="utf-8")).get("cleanup_complete", False)

    async def recover(self, request: ExecutionInput) -> ExecutionRecord:
        """Reconcile an interrupted run under the owning Executor's host lock.

        Never restart load. Remove only the recorded invocation's generator,
        preserve available output, and fail an interrupted execution explicitly.
        Cleanup errors propagate so startup cannot claim recovery succeeded.
        """
        directory = self.record_directory(request)
        record = self.read_record(request)
        operation = directory / "operation.json"
        if operation.exists() and self.needs_recovery(request):
            data = json.loads(operation.read_text(encoding="utf-8"))
            name = data["container_name"]
            if not re.fullmatch(r"atlas-k6-[a-f0-9]{32}", name):
                raise ValueError("Invalid recovery container identity")
            token = name.removeprefix("atlas-k6-")
            if data.get("ownership_label") != f"atlas.execution={token}":
                raise ValueError("Recovery ownership label mismatch")
            await self._cleanup(name, token, directory)
        if record is None:
            record = ExecutionRecord(request=request, status=ExecutionStatus.SUBMITTED, created_at=_now())
        if record.status not in {
            ExecutionStatus.SUCCEEDED, ExecutionStatus.FAILED, ExecutionStatus.TIMED_OUT, ExecutionStatus.CANCELLED,
        }:
            record = record.model_copy(update={
                "status": ExecutionStatus.FAILED, "finished_at": _now(),
                "reason": "Executor restarted; interrupted run was cleaned up and was not replayed",
                "result": RawExecutionResults(aborted_by="PROCESS_RESTART", artifacts=ExecutionArtifacts(
                    script=self._artifact(directory / "script.js"),
                    summary=self._artifact(directory / "summary.json"),
                    raw_metrics=self._artifact(directory / "metrics.json"),
                    stdout=self._artifact(directory / "stdout.log"),
                    stderr=self._artifact(directory / "stderr.log"),
                )),
            })
        record = ExecutionRecord.model_validate_json(record.model_dump_json())
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        _write_record(directory / "record.json", record)
        return record

    async def _command(self, args, **outputs):
        result = await asyncio.wait_for(
            self.runner.run(args, self.settings.command_timeout_seconds, **outputs),
            self.settings.command_timeout_seconds,
        )
        if result.code:
            raise RuntimeError(f"Docker {args[0]} failed (CLI exit code {result.code})")
        return result.stdout

    async def run(self, request: ExecutionInput) -> ExecutionRecord:
        """Run once; retain artifacts and remove only this invocation's container.

        Existing run directories are rejected, not silently executed twice. A
        higher-level Executor must provide idempotent submission/recovery.
        The configured image and atlas-local network must already exist.
        """
        request = ExecutionInput.model_validate_json(request.model_dump_json())
        script = render_script(request)
        self._check_limits(request)
        directory = self.record_directory(request)
        if "," in str(directory):
            raise ValueError("Docker mount paths containing commas are unsupported")
        directory.parent.mkdir(parents=True, exist_ok=True)
        directory.mkdir(mode=0o700)  # fail before Docker if this run already exists
        (directory / "script.js").write_text(script, encoding="utf-8")
        record_path = directory / "record.json"
        record = ExecutionRecord(request=request, status=ExecutionStatus.SUBMITTED, created_at=_now())
        _write_record(record_path, record)

        token = uuid.uuid4().hex
        name = "atlas-k6-" + token
        (directory / "operation.json").write_text(json.dumps({
            "container_name": name, "ownership_label": f"atlas.execution={token}",
            "image": self.settings.image,
        }, indent=2), encoding="utf-8")
        exit_code = None
        cancelled = False
        reason = None
        status = ExecutionStatus.FAILED
        aborted_by = None
        deadline = request.experiment_spec.load.total_duration_seconds + self.settings.overhead_seconds

        async def execute():
            nonlocal record, exit_code
            cid = await self._command([
                "create", "--pull", "never", "--name", name,
                "--label", f"atlas.execution={token}", "--network", "atlas-local",
                "--user", f"{os.getuid()}:{os.getgid()}",
                "--cpus", str(self.settings.cpu), "--memory", f"{self.settings.memory_mb}m",
                "--pids-limit", "128", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--log-opt", "max-size=10m",
                "--log-opt", "max-file=1", "--log-driver", "json-file",
                "--mount", f"type=bind,src={directory},dst=/artifacts",
                # Secret flow inputs reach k6 only here, never in the stored script.
                *[arg for key, value in flow_environment(request).items() for arg in ("--env", f"{key}={value}")],
                self.settings.image, "run", "--quiet",
                "--out", "json=/artifacts/metrics.json",
                "--summary-export", "/artifacts/summary.json", "/artifacts/script.js",
            ])
            if not re.fullmatch(r"[a-f0-9]{64}", cid):
                raise RuntimeError("Docker create returned an invalid container id")
            record = record.model_copy(update={"container_id": cid})
            _write_record(record_path, record)
            await self._command(["start", cid])
            record = record.model_copy(update={"status": ExecutionStatus.RUNNING, "started_at": _now()})
            _write_record(record_path, record)
            # docker wait's CLI exit code is not the container's exit code.
            waited = await asyncio.wait_for(self.runner.run(["wait", cid], deadline), deadline)
            if waited.code or not re.fullmatch(r"\d{1,3}", waited.stdout.strip()):
                raise RuntimeError("Could not obtain the k6 container exit code")
            exit_code = int(waited.stdout.strip())

        try:
            await asyncio.wait_for(execute(), deadline)
            status = ExecutionStatus.SUCCEEDED if exit_code == 0 else ExecutionStatus.FAILED
            if exit_code:
                reason = f"k6 exited with code {exit_code}"
        except TimeoutError:
            status, aborted_by, reason = ExecutionStatus.TIMED_OUT, "TIMEOUT", "Execution deadline exceeded"
        except asyncio.CancelledError:
            cancelled = True
            status, aborted_by, reason = ExecutionStatus.CANCELLED, "TASK_CANCELLED", "Execution task cancelled"
        except Exception as exc:
            reason = f"Execution failed ({type(exc).__name__})"
        finally:
            try:
                await self._cleanup(name, token, directory)
            except Exception as exc:
                status = ExecutionStatus.FAILED
                reason = f"Cleanup failed ({type(exc).__name__}); inspect the retained run record"
            artifacts = ExecutionArtifacts(
                script=str(directory / "script.js"),
                summary=self._artifact(directory / "summary.json"),
                raw_metrics=self._artifact(directory / "metrics.json"),
                stdout=self._artifact(directory / "stdout.log"),
                stderr=self._artifact(directory / "stderr.log"),
            )
            if status == ExecutionStatus.SUCCEEDED and (not artifacts.summary or not artifacts.raw_metrics):
                status, reason = ExecutionStatus.FAILED, "k6 exited without the expected result files"
            record = record.model_copy(update={
                "status": status, "finished_at": _now(), "reason": reason,
                "result": RawExecutionResults(exit_code=exit_code, artifacts=artifacts, aborted_by=aborted_by),
            })
            record = ExecutionRecord.model_validate_json(record.model_dump_json())
            _write_record(record_path, record)
        if cancelled:
            raise asyncio.CancelledError
        return record

    async def _cleanup(self, name, token, directory):
        # A create timeout can leave a container even if no id was returned.
        # Match both a fresh invocation label and an exact name before removing.
        ids = (await self._command([
            "ps", "--all", "--quiet", "--no-trunc", "--filter", f"name=^/{name}$",
            "--filter", f"label=atlas.execution={token}",
        ])).split()
        for cid in ids:
            if not re.fullmatch(r"[a-f0-9]{64}", cid):
                raise RuntimeError("Invalid owned-container id")
            try:
                running = await self._command(["inspect", "--format", "{{.State.Running}}", cid])
                if running == "true":
                    await self._command(["kill", cid])
                await self._command(
                    ["logs", cid], stdout_path=directory / "stdout.log", stderr_path=directory / "stderr.log",
                )
            finally:
                await self._command(["rm", "--force", cid])
        operation = directory / "operation.json"
        if operation.exists():
            data = json.loads(operation.read_text(encoding="utf-8"))
            data["cleanup_complete"] = True
            pending = directory / ".operation.pending"
            pending.write_text(json.dumps(data, indent=2), encoding="utf-8")
            pending.replace(operation)

    @staticmethod
    def _artifact(path):
        return str(path) if path.is_file() else None

    @staticmethod
    def _check_limits(request):
        load = request.experiment_spec.load
        campaign = request.campaign_spec
        if campaign.target.type == TargetType.ENDPOINT:
            check_endpoint_run(request)
        elif campaign.target.type != TargetType.DOCKER_IMAGE:
            raise ValueError("The local runtime requires a provisioned Docker image or a running endpoint")
        else:
            endpoint = urlsplit(request.deployment.service_endpoint)
            if (endpoint.hostname != request.deployment.service_name
                    or campaign.target.port is None or endpoint.port != campaign.target.port):
                raise ValueError("Deployment endpoint differs from the service name or approved port")
        if load.rate_rps > campaign.constraints.execution.max_rps:
            raise ValueError("Rate exceeds campaign limit")
        if load.total_duration_seconds > campaign.constraints.execution.max_experiment_duration_sec:
            raise ValueError("Duration exceeds campaign limit")
        if (campaign.objective.type.value == "performance_characterization"
                and load.rate_rps != campaign.workload.target_rps):
            raise ValueError("Rate differs from the approved characterization workload")
