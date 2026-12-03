"""harness-service internal API, matching coordinator-service's operations.py.

| Route                                                   | Component (owner)                       |
|---------------------------------------------------------|-----------------------------------------|
| POST /internal/v1/request-validation                    | Request Validator (Remi)                |
| POST /internal/v1/policy/decisions                      | Policy Validator (Yuanke; basic)        |
| POST /internal/v1/provisioning/authorize                | Provisioning Worker authorize (Akul)    |
| POST /internal/v1/deployments                           | Provisioning Worker deploy (Akul)       |
| GET/DELETE /internal/v1/deployments/{campaign}/{dep}    | Provisioning Worker status/cleanup      |
| POST /internal/v1/endpoints, GET /internal/v1/endpoints | Running endpoints: register, allowlist |
| POST /internal/v1/runs, GET /runs/{id}, POST .../cancel | Experiment Executor, k6 (Lareina)       |
| POST /internal/v1/evidence                              | Result Processor (Yuanke; basic)        |
| POST /internal/v1/cleanup/orphans                       | Provisioning Worker orphan recovery    |

This container holds the Docker credentials (the socket): it deploys the service under test with Docker Compose and
runs k6 in throw-away containers on the `atlas-local` network.
"""

import inspect
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from atlas_contracts.compose import names_for_ids
from atlas_contracts.endpoints import AddAllowedEndpoint, RemoveAllowedEndpoint
from atlas_contracts.execution import TERMINAL_STATUSES, ExecutionInput
from atlas_contracts.provisioning import (
    OrphanCleanupRequest,
    AuthorizedProvisioning,
    DeploymentStatus,
    ProvisioningContext,
    ProvisioningResult,
    ProvisioningWorkerResult,
)

from atlas_harness import __version__
from atlas_harness.config import HarnessSettings
from atlas_harness.endpoint_allowlist import AllowlistError, EndpointAllowlist
from atlas_harness.executor.executor import ExperimentExecutor
from atlas_harness.executor.k6.k8s_runtime import K8sK6Runtime, K8sRuntimeSettings
from atlas_harness.executor.k6.runtime import K6Runtime, RuntimeSettings
from atlas_harness.policy_validator.basic import BasicPolicyValidator
from atlas_harness.provisioning_worker.external import ExternalEndpoints
from atlas_harness.provisioning_worker.kubernetes import KubernetesProvisioningWorker, KubernetesSettings
from atlas_harness.provisioning_worker.worker import ProvisioningWorker, WorkerSettings
from atlas_harness.request_validator.validator import (
    HttpProbe,
    RequestValidator,
    no_probe,
)
from atlas_harness.result_processor.k6 import process
from atlas_harness.result_processor.retrieval import ArtifactUnavailable, ensure_raw_metrics

log = logging.getLogger("atlas_harness")


class ValidationBody(BaseModel):
    request_id: str
    user_id: str
    specs: list[dict[str, Any]]
    total_budget_usd: float | None = None


class AuthorizeBody(BaseModel):
    context: ProvisioningContext
    proposal: ProvisioningResult


class CancelBody(BaseModel):
    reason: str = "user_stop"


def build_runtime(settings: HarnessSettings, root):
    """Select how the Executor runs k6: a local Docker container or a Kubernetes Job."""
    if settings.executor_backend == "kubernetes":
        return K8sK6Runtime(
            K8sRuntimeSettings(
                state_dir=root / "executor" / "runs",
                namespace=settings.k8s_namespace,
                service_account=settings.k8s_job_service_account,
                bucket=settings.artifact_bucket,
                artifact_prefix=settings.artifact_prefix,
                gcp_project=settings.gcp_project,
                image=settings.k6_image,
                cpu=settings.k6_cpu,
                memory_mb=settings.k6_memory_mb,
                overhead_seconds=settings.k8s_overhead_seconds,
            )
        )
    return K6Runtime(
        RuntimeSettings(
            state_dir=root / "executor" / "runs",
            image=settings.k6_image,
            cpu=settings.k6_cpu,
            memory_mb=settings.k6_memory_mb,
        )
    )


def create_app(settings: HarnessSettings | None = None) -> FastAPI:
    settings = settings or HarnessSettings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    root = settings.runtime_dir.resolve()
    # Running endpoints: the configured list plus an administrator's additions, read on every use.
    allowlist = EndpointAllowlist(root / "allowlist" / "endpoints.json", editable=settings.endpoint_allowlist_editable)
    validator = RequestValidator(
        probe=HttpProbe() if settings.probe_endpoints else no_probe, allowed_endpoints=allowlist.origins
    )
    if settings.provisioning_backend == "kubernetes":
        worker = KubernetesProvisioningWorker(
            KubernetesSettings(
                namespace=settings.target_namespace,
                readiness_timeout_seconds=settings.target_readiness_timeout_seconds,
                max_cpu=settings.max_service_cpu,
                max_memory_mb=settings.max_service_memory_mb,
            )
        )
    else:
        worker = ProvisioningWorker(
            WorkerSettings(
                state_dir=root / "provisioning",
                probe_mode=settings.probe_mode,
                readiness_timeout_seconds=settings.readiness_timeout_seconds,
                max_cpu=settings.max_service_cpu,
                max_memory_mb=settings.max_service_memory_mb,
            )
        )
    runtime = build_runtime(settings, root)
    # Only the Kubernetes Executor keeps run files in a bucket; local Docker runs have nothing to fetch.
    artifact_store = runtime.store if isinstance(runtime, K8sK6Runtime) else None
    executor: ExperimentExecutor | None = None

    def active_runs() -> int:
        if executor is None or not executor._started:
            return 0
        return sum(1 for entry in executor._entries() if entry.record.status not in TERMINAL_STATUSES)

    policy = BasicPolicyValidator(root / "policy", active_runs, settings.max_concurrent_runs)

    # Running endpoints: allowlisted (read on every use, so an administrator's change applies to the next run).
    external = ExternalEndpoints(root / "endpoints", allowlist.origins)

    async def worker_status(campaign_id, deployment_id):
        registered = external.get_status(campaign_id, deployment_id)
        if registered is not None:
            return registered
        if inspect.iscoroutinefunction(worker.get_status):
            return await worker.get_status(campaign_id, deployment_id)
        return await run_in_threadpool(worker.get_status, campaign_id, deployment_id)

    async def verify_execution(request: ExecutionInput) -> None:
        """The Executor runs k6 only for a policy-authorized plan against this worker's READY deployment."""
        plan = policy.authorized_plan(request.run_id)
        if plan is None or plan.get("experiment_id") != request.experiment_id:
            raise PermissionError("run_id was not authorized by the Policy Validator")
        if plan.get("experiment_spec") != request.experiment_spec.model_dump(mode="json"):
            raise PermissionError("experiment spec differs from the authorized plan")
        deployment = await worker_status(request.campaign_id, request.deployment.deployment_id)
        if deployment is None or deployment.status != DeploymentStatus.READY:
            raise PermissionError("the deployment is not READY in the Provisioning Worker")
        if deployment.service_endpoint != request.deployment.service_endpoint:
            raise PermissionError("deployment endpoint differs from the worker's record")
        if deployment.backend == "external" and not external.is_allowed(deployment.service_endpoint or ""):
            raise PermissionError("the endpoint is no longer on the platform's allowlist")

    executor = ExperimentExecutor(verify_execution=verify_execution, state_dir=root / "executor", runtime=runtime)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await executor.start()  # reconciles any run interrupted by a restart (never replays load)
        log.info("harness-service %s ready; runtime dir %s", __version__, root)
        yield
        await executor.close()
        if isinstance(worker, KubernetesProvisioningWorker):
            await worker.kube.close()

    app = FastAPI(title="ATLAS harness-service (internal)", version=__version__, lifespan=lifespan)
    app.state.executor, app.state.worker, app.state.policy = executor, worker, policy

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict:
        return {
            "status": "ready",
            "runtime_dir": str(root),
            "k6_image": settings.k6_image,
            "executor_backend": settings.executor_backend,
            "provisioning_backend": settings.provisioning_backend,
            "active_runs": active_runs(),
        }

    @app.post("/internal/v1/request-validation")
    async def request_validation(body: ValidationBody) -> dict:
        result = await run_in_threadpool(
            validator.validate, body.request_id, body.user_id, body.specs, body.total_budget_usd or 0.0
        )
        return result.model_dump(mode="json")

    @app.post("/internal/v1/policy/decisions")
    async def policy_decision(body: dict[str, Any]) -> dict:
        return policy.decide(body)

    @app.post("/internal/v1/provisioning/authorize")
    async def authorize(body: AuthorizeBody) -> dict:
        try:
            return worker.authorize(body.context, body.proposal).model_dump(mode="json")
        except ValueError as exc:  # the coordinator treats 422 as "manifests rejected"
            raise HTTPException(422, str(exc)) from exc

    @app.post("/internal/v1/deployments")
    async def deploy(authorized: AuthorizedProvisioning) -> dict:
        try:
            return (await worker.deploy(authorized)).model_dump(mode="json")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/internal/v1/endpoints")
    async def register_endpoint(context: ProvisioningContext) -> dict:
        try:
            return (await external.register(context)).model_dump(mode="json")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/internal/v1/endpoints")
    async def allowed_endpoints() -> dict:
        return {"items": list(allowlist.origins())}

    # The allowlist with where each entry comes from, for administrators (the coordinator checks the role).
    @app.get("/internal/v1/endpoint-allowlist")
    async def endpoint_allowlist() -> dict:
        return {"editable": allowlist.editable, "items": [e.model_dump() for e in allowlist.entries()]}

    @app.post("/internal/v1/endpoint-allowlist", status_code=201)
    async def add_allowed_endpoint(request: AddAllowedEndpoint) -> dict:
        if not allowlist.editable:
            raise HTTPException(403, "the allowlist is managed in the deployment's configuration here")
        try:
            entry = allowlist.add(request)
        except AllowlistError as exc:
            raise HTTPException(422, str(exc)) from exc
        log.info("endpoint allowlist: %s added %s", request.added_by, entry.origin)
        return entry.model_dump()

    @app.post("/internal/v1/endpoint-allowlist/remove")
    async def remove_allowed_endpoint(request: RemoveAllowedEndpoint) -> dict:
        if not allowlist.editable:
            raise HTTPException(403, "the allowlist is managed in the deployment's configuration here")
        try:
            allowlist.remove(request.origin)
        except AllowlistError as exc:
            raise HTTPException(422, str(exc)) from exc
        log.info("endpoint allowlist: %s removed %s", request.removed_by, request.origin)
        return {"removed": request.origin}

    @app.get("/internal/v1/deployments/{campaign_id}/{deployment_id}")
    async def deployment_status(campaign_id: str, deployment_id: str) -> dict:
        result = await worker_status(campaign_id, deployment_id)
        if result is None:
            raise HTTPException(404, "unknown deployment")
        return result.model_dump(mode="json")

    @app.delete("/internal/v1/deployments/{campaign_id}/{deployment_id}")
    async def deployment_cleanup(campaign_id: str, deployment_id: str) -> dict:
        result = external.cleanup(campaign_id, deployment_id) or await worker.cleanup(campaign_id, deployment_id)
        if result is None:  # never created here: nothing to remove (DELETE is idempotent)
            project, service = names_for_ids(campaign_id, deployment_id)
            result = ProvisioningWorkerResult(
                campaign_id=campaign_id,
                deployment_id=deployment_id,
                status=DeploymentStatus.DELETED,
                backend=settings.provisioning_backend,
                namespace=settings.target_namespace if settings.provisioning_backend == "kubernetes" else None,
                project_name=project,
                service_name=service,
                reason="unknown deployment: nothing to clean up",
            )
        return result.model_dump(mode="json")

    @app.post("/internal/v1/runs")
    async def submit_run(request: ExecutionInput, idempotency_key: str | None = Header(default=None)) -> dict:
        try:
            handle = await executor.submit(request, idempotency_key or request.run_id)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return handle.model_dump(mode="json")

    @app.get("/internal/v1/runs/{run_id}")
    async def run_status(run_id: str) -> dict:
        try:
            return executor.get_record(run_id).model_dump(mode="json")
        except KeyError as exc:
            raise HTTPException(404, "unknown run") from exc

    @app.post("/internal/v1/runs/{run_id}/cancel")
    async def cancel_run(run_id: str, body: CancelBody) -> dict:
        try:
            return (await executor.cancel(run_id, body.reason or "stop")).model_dump(mode="json")
        except KeyError as exc:
            raise HTTPException(404, "unknown run") from exc

    @app.post("/internal/v1/evidence")
    async def evidence(body: dict[str, Any]) -> dict:
        try:
            body = await ensure_raw_metrics(
                body, root, artifact_store, settings.artifact_bucket, settings.artifact_prefix
            )
        except ArtifactUnavailable as exc:
            # 503 is retried by the Coordinator; an unreadable bucket is not an INVALID measurement.
            raise HTTPException(503, str(exc)) from exc
        return process(body, root)

    @app.post("/internal/v1/cleanup/orphans")
    async def cleanup_orphans(body: OrphanCleanupRequest) -> dict:
        return (await worker.cleanup_orphans(body)).model_dump(mode="json")

    return app
