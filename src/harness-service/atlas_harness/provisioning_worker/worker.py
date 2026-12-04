"""Existing harness provisioning component: validate, deploy, inspect, and clean up."""

import asyncio
from collections.abc import Awaitable, Callable
import json
import os
import shutil
import sys
from pathlib import Path
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas_contracts.compose import (
    NETWORK,
    builds_locally,
    bundle_hash,
    check_manifests,
    deployment_names,
    names_for_ids,
    image_for_context,
)
from atlas_contracts.git_hosts import git_host_allowed, git_hosts_from_env
from atlas_contracts.provisioning import (
    OrphanCleanupRequest,
    OrphanCleanupReply,
    AuthorizedProvisioning,
    DeploymentStatus,
    ProvisioningContext,
    ProvisioningResult,
    ProvisioningStatus,
    ProvisioningWorkerResult,
)
from .runtime import CommandError, CommandRunner, DockerCLI, fetch_git, probe_endpoint
from .store import DeploymentRecord, DeploymentStore, atomic_write


class WorkerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    upload_root: Path | None = Field(
        default_factory=lambda: Path(os.environ["ATLAS_UPLOAD_ROOT"]) if os.environ.get("ATLAS_UPLOAD_ROOT") else None
    )
    state_dir: Path = Path("runtime-artifacts/provisioning")
    max_cpu: float = Field(default=4, gt=0, allow_inf_nan=False)
    max_memory_mb: int = Field(default=4096, gt=0)
    command_timeout_seconds: float = Field(default=120, gt=0, allow_inf_nan=False)
    readiness_timeout_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)
    probe_timeout_seconds: float = Field(default=2, gt=0, allow_inf_nan=False)
    poll_interval_seconds: float = Field(default=0.5, gt=0, allow_inf_nan=False)
    lock_timeout_seconds: float = Field(default=10, gt=0, allow_inf_nan=False)
    deploy_timeout_seconds: float = Field(default=240, gt=0, allow_inf_nan=False)
    # Git targets: cloning and `docker build` run inside the deploy call, with their own extra allowance.
    build_timeout_seconds: float = Field(default=600, gt=0, allow_inf_nan=False)
    max_source_bytes: int = Field(default=500 * 1024**2, gt=0)
    git_hosts: tuple[str, ...] = Field(default_factory=git_hosts_from_env)  # checked again before every clone
    cleanup_timeout_seconds: float = Field(default=45, gt=0, allow_inf_nan=False)
    probe_mode: Literal["host", "network"] = "host"


class ProvisioningWorker:
    def __init__(
        self,
        settings: WorkerSettings | None = None,
        runner: CommandRunner | None = None,
        probe: Callable[[str, str | None, float], Awaitable[bool]] = probe_endpoint,
        fetch_source: Callable[[str, str | None, Path, float], Awaitable[str]] = fetch_git,
    ):
        self.settings = settings or WorkerSettings()
        self.runner = runner or DockerCLI()
        self.probe = probe
        self.fetch_source = fetch_source
        self.store = DeploymentStore(self.settings.state_dir)

    def _validate(self, authorized: AuthorizedProvisioning) -> None:
        context = authorized.context
        if authorized.backend != "compose" or context.backend != "compose":
            raise ValueError("This worker is configured for Compose")
        if context.service.cpu > self.settings.max_cpu or context.service.memory_mb > self.settings.max_memory_mb:
            raise ValueError("Requested CPU or memory exceeds the worker's local platform limits")
        if bundle_hash(authorized.compose_yaml) != authorized.bundle_sha256:
            raise ValueError("Compose bundle hash mismatch")
        check_manifests(context, authorized.compose_yaml)

    def authorize(self, context: ProvisioningContext, proposal: ProvisioningResult) -> AuthorizedProvisioning:
        """Independent harness check against the original trusted coordinator context."""
        if proposal.backend != "compose" or context.backend != "compose":
            raise ValueError("This worker is configured for Compose")
        if proposal.status != ProvisioningStatus.PROPOSE:
            raise ValueError("Only a PROPOSE result can be authorized")
        if (proposal.campaign_id, proposal.deployment_id, proposal.service_name) != (
            context.campaign_id,
            context.deployment_id,
            deployment_names(context)[1],
        ):
            raise ValueError("Proposal identity does not match the coordinator context")
        authorized = AuthorizedProvisioning(
            context=context, compose_yaml=proposal.compose_yaml, bundle_sha256=bundle_hash(proposal.compose_yaml)
        )
        self._validate(authorized)
        return authorized

    def _result(self, context: ProvisioningContext, status: DeploymentStatus, **fields) -> ProvisioningWorkerResult:
        project, service = deployment_names(context)
        return ProvisioningWorkerResult(
            campaign_id=context.campaign_id,
            deployment_id=context.deployment_id,
            status=status,
            project_name=project,
            service_name=service,
            **fields,
        )

    def _compose(self, context: ProvisioningContext) -> list[str]:
        project, _ = deployment_names(context)
        return [
            "compose",
            "--project-name",
            project,
            "--env-file",
            "/dev/null",
            "--file",
            str(self.store.directory(project) / "compose.yaml"),
        ]

    def _save(self, authorized: AuthorizedProvisioning, result: ProvisioningWorkerResult) -> None:
        self.store.write(result.project_name, DeploymentRecord(authorized=authorized, result=result))

    async def _run(self, args: list[str], timeout: float | None = None) -> str:
        duration = self.settings.command_timeout_seconds if timeout is None else timeout
        return await asyncio.wait_for(self.runner.run(args, duration), duration)

    async def _load_upload(self, context: ProvisioningContext) -> None:
        upload = context.campaign.target.upload
        if upload is None:
            return
        project, _ = deployment_names(context)
        normalized = self.store.directory(project) / "image-load.tar"
        tag = image_for_context(context)
        args = [
            sys.executable,
            "-m",
            "atlas_contracts.image_archive",
            upload.path,
            str(normalized),
            upload.sha256 or "",
            str(self.settings.upload_root or ""),
            tag,
        ]
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), self.settings.command_timeout_seconds)
            if process.returncode:
                raise ValueError(stderr.decode().strip()[-2000:] or "Invalid image archive")
            image_id = stdout.decode().strip()
            if not image_id.startswith("sha256:") or len(image_id) != 71:
                raise ValueError("Archive validation returned an invalid image identity")
            # Only our deployment tag is present in the normalized archive. Docker Desktop's
            # containerd store uses a manifest ID, which can differ from the config digest.
            atomic_write(self.store.directory(project) / "image-load-started", tag)
            await self._run(["image", "load", "--input", str(normalized)])
            actual = (await self._run(["image", "inspect", "--format", "{{.Id}}", tag])).strip()
            if not actual.startswith("sha256:") or len(actual) != 71:
                raise ValueError("Docker did not load the expected deployment image")
            atomic_write(self.store.directory(project) / "image-id", actual)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            normalized.unlink(missing_ok=True)

    async def _build_git(self, context: ProvisioningContext) -> None:
        """Clone the repository and build its top-level Dockerfile into this deployment's own tag. Docker's layer
        cache makes the rebuild for each later round of the same commit fast."""
        git = context.campaign.target.git
        if git is None:
            return
        directory = self.store.directory(deployment_names(context)[0])
        source = directory / "source"
        shutil.rmtree(source, ignore_errors=True)
        tag = image_for_context(context)
        if not git_host_allowed(git.url, self.settings.git_hosts):
            raise ValueError("The repository is not on an allowlisted Git host (ATLAS_ALLOWED_GIT_HOSTS)")
        try:
            commit = await self.fetch_source(git.url, git.ref, source, self.settings.build_timeout_seconds)
            size = sum(f.stat().st_size for f in source.rglob("*") if f.is_file() and not f.is_symlink())
            if size > self.settings.max_source_bytes:
                raise ValueError(
                    f"The repository is {size / 1e6:.0f} MB, above the "
                    f"{self.settings.max_source_bytes / 1e6:.0f} MB limit"
                )
            dockerfile = source / "Dockerfile"
            if dockerfile.is_symlink() or not dockerfile.is_file():
                raise ValueError("The repository has no Dockerfile at its top level")
            atomic_write(directory / "source-commit", commit)
            atomic_write(directory / "image-load-started", tag)
            await self._run(
                ["build", "--quiet", "--tag", tag, "--file", str(dockerfile), str(source)],
                timeout=self.settings.build_timeout_seconds,
            )
            actual = (await self._run(["image", "inspect", "--format", "{{.Id}}", tag])).strip()
            if not actual.startswith("sha256:") or len(actual) != 71:
                raise ValueError("Docker did not build the expected deployment image")
            atomic_write(directory / "image-id", actual)
        finally:
            shutil.rmtree(source, ignore_errors=True)

    async def _remove_upload_tag(self, context: ProvisioningContext) -> None:
        marker = self.store.directory(deployment_names(context)[0]) / "image-id"
        started = marker.with_name("image-load-started")
        if not builds_locally(context) or not started.exists():
            return
        tag = image_for_context(context)
        if started.read_text() != tag:
            raise ValueError("Stored image ownership does not match deployment")
        # Listing an absent tag succeeds; an unavailable daemon must still fail cleanup.
        actual = (await self._run(["image", "ls", "--no-trunc", "--quiet", tag])).strip()
        if actual:
            if marker.exists() and actual != marker.read_text():
                raise ValueError("Refusing to remove an image tag with changed identity")
            await self._run(["image", "rm", tag])
        marker.unlink(missing_ok=True)
        started.unlink(missing_ok=True)

    async def _ensure_network(self) -> None:
        try:
            await self._run(["network", "inspect", NETWORK])
        except CommandError:
            try:
                await self._run(["network", "create", "--label", "atlas.managed=true", NETWORK])
            except CommandError:
                # Another campaign can create the shared network between inspect and create.
                await self._run(["network", "inspect", NETWORK])

    async def _inspect(self, context: ProvisioningContext, timeout: float | None = None) -> list[dict]:
        project, service = deployment_names(context)
        ids = (await self._run(self._compose(context) + ["ps", "--all", "--quiet", service], timeout)).split()
        if not ids:
            return []
        containers = json.loads(await self._run(["inspect", *ids], timeout))
        for container in containers:
            labels = container.get("Config", {}).get("Labels", {})
            if (
                labels.get("atlas.deployment") != project
                or labels.get("atlas.managed") != "true"
                or labels.get("com.docker.compose.project") != project
                or labels.get("com.docker.compose.service") != service
            ):
                raise ValueError("Refusing to manage a container without matching ownership labels")
        return containers

    async def _ready(self, context: ProvisioningContext) -> tuple[list[str], str, str]:
        deadline = time.monotonic() + self.settings.readiness_timeout_seconds
        _, service = deployment_names(context)
        service_endpoint = f"http://{service}:{context.campaign.target.port}"
        while time.monotonic() < deadline:
            remaining = max(0.001, deadline - time.monotonic())
            # The whole readiness operation is also bounded by deploy().
            containers = await self._inspect(context, min(remaining, self.settings.command_timeout_seconds))
            if len(containers) > 1:
                raise ValueError("V1 permits exactly one target container")
            if containers:
                container = containers[0]
                state = container["State"]
                if state.get("Status") in {"exited", "dead"}:
                    raise RuntimeError(f"Target container stopped with exit code {state.get('ExitCode')}")
                ports = (
                    container.get("NetworkSettings", {}).get("Ports", {}).get(f"{context.campaign.target.port}/tcp")
                    or []
                )
                if state.get("Running") and ports:
                    host_port = int(ports[0]["HostPort"])
                    host_endpoint = f"http://127.0.0.1:{host_port}"
                    endpoint = host_endpoint if self.settings.probe_mode == "host" else service_endpoint
                    timeout = min(self.settings.probe_timeout_seconds, max(0.001, deadline - time.monotonic()))
                    try:
                        ready = await asyncio.wait_for(
                            self.probe(endpoint, context.campaign.target.health_path, timeout), timeout
                        )
                    except TimeoutError:
                        ready = False
                    if ready:
                        return [container["Id"]], service_endpoint, host_endpoint
            await asyncio.sleep(min(self.settings.poll_interval_seconds, max(0, deadline - time.monotonic())))
        raise TimeoutError("Target did not become ready before the deadline")

    async def _known_ids(self, context: ProvisioningContext) -> list[str]:
        try:
            return [item["Id"] for item in await self._inspect(context, min(5, self.settings.command_timeout_seconds))]
        except Exception:
            return []  # project identity and manifest still permit a subsequent cleanup retry

    async def deploy(self, authorized: AuthorizedProvisioning) -> ProvisioningWorkerResult:
        # Re-parse to avoid trusting unchecked model_copy/model_construct objects from local callers.
        authorized = AuthorizedProvisioning.model_validate_json(authorized.model_dump_json())
        self._validate(authorized)
        context = authorized.context
        project, service = deployment_names(context)
        async with self.store.lock(project, self.settings.lock_timeout_seconds):
            if (self.store.directory(project) / ".deleted").exists():
                raise ValueError("Deployment was cleaned up; use a new deployment id")
            previous = self.store.read(project)
            if previous is not None and previous.authorized != authorized:
                raise ValueError("Deployment id already belongs to another bundle/context; use a new id")
            if previous is not None and previous.result.status == DeploymentStatus.DELETED:
                raise ValueError("Deployment was cleaned up; use a new deployment id")
            atomic_write(self.store.directory(project) / "compose.yaml", authorized.compose_yaml)
            self._save(authorized, self._result(context, DeploymentStatus.DEPLOYING))
            try:
                extra = self.settings.build_timeout_seconds if context.campaign.target.git else 0
                async with asyncio.timeout(self.settings.deploy_timeout_seconds + extra):
                    await self._run(self._compose(context) + ["config", "--quiet"])
                    await self._load_upload(context)
                    await self._build_git(context)
                    await self._ensure_network()
                    # Check existing container ownership before reconciling a retry.
                    await self._inspect(context)
                    await self._run(
                        self._compose(context)
                        + [
                            "up",
                            "--detach",
                            "--no-build",
                            "--no-deps",
                            "--pull",
                            "never" if builds_locally(context) else "missing",
                            service,
                        ]
                    )
                    ids, endpoint, host = await asyncio.wait_for(
                        self._ready(context), self.settings.readiness_timeout_seconds
                    )
                    result = self._result(
                        context,
                        DeploymentStatus.READY,
                        container_ids=ids,
                        service_endpoint=endpoint,
                        host_endpoint=host,
                    )
            except asyncio.CancelledError:
                self._save(
                    authorized,
                    self._result(
                        context, DeploymentStatus.FAILED, reason="Deployment cancelled; request cleanup before retrying"
                    ),
                )
                raise
            except Exception as exc:
                reason = (
                    "Deployment command or readiness check timed out" if isinstance(exc, TimeoutError) else str(exc)
                )
                result = self._result(
                    context,
                    DeploymentStatus.FAILED,
                    reason=reason or type(exc).__name__,
                    container_ids=await self._known_ids(context),
                )
            self._save(authorized, result)
            return result

    def get_status(self, campaign_id: str, deployment_id: str) -> ProvisioningWorkerResult | None:
        project = self._project(campaign_id, deployment_id)
        record = self.store.read(project)
        return record.result if record else None

    @staticmethod
    def _project(campaign_id: str, deployment_id: str) -> str:
        return names_for_ids(campaign_id, deployment_id)[0]

    async def cleanup(
        self, campaign_id: str, deployment_id: str, *, older_than: float | None = None
    ) -> ProvisioningWorkerResult | None:
        project = self._project(campaign_id, deployment_id)
        async with self.store.lock(project, self.settings.lock_timeout_seconds):
            if older_than is not None:
                path = self.store.directory(project) / "record.json"
                if not path.exists() or path.stat().st_mtime > older_than:
                    return None  # recheck under lock: a concurrent deployment may have refreshed the record
            record = self.store.read(project)
            if record is None:
                # Fence delayed deploy requests even when DELETE arrived before the original POST.
                atomic_write(self.store.directory(project) / ".deleted", "deleted\n")
                return None  # never infer or delete Docker objects for an unknown deployment
            if record.result.status == DeploymentStatus.DELETED:
                return record.result
            authorized = record.authorized
            context = authorized.context
            try:
                async with asyncio.timeout(self.settings.cleanup_timeout_seconds):
                    # Cleanup keeps working if the operator subsequently lowers resource caps.
                    if bundle_hash(authorized.compose_yaml) != authorized.bundle_sha256:
                        raise ValueError("Stored bundle hash mismatch")
                    check_manifests(context, authorized.compose_yaml)
                    atomic_write(self.store.directory(project) / "compose.yaml", authorized.compose_yaml)
                    await self._inspect(context)
                    await self._run(
                        self._compose(context) + ["rm", "--stop", "--force", "--volumes", deployment_names(context)[1]]
                    )
                    if await self._inspect(context):
                        raise RuntimeError("Target containers remain after cleanup")
                    await self._remove_upload_tag(context)
                    result = self._result(context, DeploymentStatus.DELETED)
                    atomic_write(self.store.directory(project) / ".deleted", "deleted\n")
            except Exception as exc:
                reason = "Cleanup timed out" if isinstance(exc, TimeoutError) else str(exc)
                result = self._result(
                    context,
                    DeploymentStatus.FAILED,
                    reason=reason or type(exc).__name__,
                    container_ids=await self._known_ids(context),
                )
            self._save(authorized, result)
            return result

    async def cleanup_orphans(self, request: OrphanCleanupRequest) -> OrphanCleanupReply:
        """Sweep at most one stale, inactive deployment per call, using normal ownership-checked cleanup.

        Active campaigns are always protected. Fresh records are protected against inventory/deploy races.
        No Docker-wide prune or deletion of containers lacking a durable ATLAS record is performed.
        """
        cutoff = time.time() - request.older_than_seconds
        active = set(request.active_campaign_ids)
        skipped = failed = 0
        paths = sorted(self.store.root.glob("*/record.json"), key=lambda p: p.stat().st_mtime)
        for path in paths:
            try:
                record = self.store.read(path.parent.name)
                context = record.authorized.context
                if path.parent.name != self._project(context.campaign_id, context.deployment_id):
                    raise ValueError("Stored deployment identity does not match its directory")
                if (
                    record.result.status == DeploymentStatus.DELETED
                    or context.campaign_id in active
                    or path.stat().st_mtime > cutoff
                ):
                    skipped += 1
                    continue
            except Exception:
                failed += 1  # malformed records are never treated as successful deletion
                continue
            try:
                result = await self.cleanup(context.campaign_id, context.deployment_id, older_than=cutoff)
            except Exception:
                return OrphanCleanupReply(failed=failed + 1, skipped=skipped)
            return OrphanCleanupReply(
                deleted=int(result is not None and result.status == DeploymentStatus.DELETED),
                failed=failed + int(result is not None and result.status != DeploymentStatus.DELETED),
                skipped=skipped + int(result is None),
            )
        return OrphanCleanupReply(failed=failed, skipped=skipped)
