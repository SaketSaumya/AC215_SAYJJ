"""Running-endpoint targets. Nothing is deployed: the harness records an allowlisted, healthy endpoint as an
"external" READY deployment, so the Executor keeps its single rule of running k6 only against a deployment this
service recorded. The allowlist (ATLAS_ALLOWED_ENDPOINTS) is checked here, by the Request Validator, and again
before every run; removing an endpoint from it stops new runs against it."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

from atlas_contracts.campaign import TargetType
from atlas_contracts.compose import names_for_ids
from atlas_contracts.endpoints import allowed_origins, endpoint_origin
from atlas_contracts.provisioning import DeploymentStatus, ProvisioningContext, ProvisioningWorkerResult

from .runtime import probe_endpoint
from .store import atomic_write

Probe = Callable[[str, str | None, float], Awaitable[bool]]


class ExternalEndpoints:
    def __init__(self, state_dir: Path, allowed: Callable[[], tuple[str, ...]], probe: Probe = probe_endpoint,
                 probe_timeout_seconds: float = 5, attempts: int = 3):
        self.root = Path(state_dir).resolve()
        self.allowed = allowed
        self.probe = probe
        self.probe_timeout_seconds = probe_timeout_seconds
        self.attempts = attempts

    def is_allowed(self, url: str) -> bool:
        try:
            return endpoint_origin(url) in allowed_origins(self.allowed())
        except ValueError:
            return False

    def _path(self, campaign_id: str, deployment_id: str) -> Path:
        return self.root / f"{names_for_ids(campaign_id, deployment_id)[0]}.json"

    def _result(self, context: ProvisioningContext, status: DeploymentStatus, **fields) -> ProvisioningWorkerResult:
        project, service = names_for_ids(context.campaign_id, context.deployment_id)
        return ProvisioningWorkerResult(campaign_id=context.campaign_id, deployment_id=context.deployment_id,
                                        status=status, project_name=project, service_name=service,
                                        backend="external", **fields)

    async def register(self, context: ProvisioningContext) -> ProvisioningWorkerResult:
        target = context.campaign.target
        if target.type is not TargetType.ENDPOINT or not target.url:
            raise ValueError("Only endpoint targets can be registered")
        existing = self.get_status(context.campaign_id, context.deployment_id)
        if existing is not None and existing.status is not DeploymentStatus.FAILED:
            return existing  # idempotent retry of the same registration
        origin = endpoint_origin(target.url)
        if not self.is_allowed(origin):
            result = self._result(context, DeploymentStatus.FAILED,
                                  reason="the endpoint is not on the platform's allowlist; ask an administrator")
        else:
            healthy = False
            for attempt in range(self.attempts):
                if await self.probe(origin, target.health_path, self.probe_timeout_seconds):
                    healthy = True
                    break
                if attempt + 1 < self.attempts:
                    await asyncio.sleep(1)
            result = (self._result(context, DeploymentStatus.READY, service_endpoint=origin, host_endpoint=origin)
                      if healthy else
                      self._result(context, DeploymentStatus.FAILED,
                                   reason=f"health check of {origin}{target.health_path or '/'} failed"))
        atomic_write(self._path(context.campaign_id, context.deployment_id), result.model_dump_json(indent=2))
        return result

    def get_status(self, campaign_id: str, deployment_id: str) -> ProvisioningWorkerResult | None:
        path = self._path(campaign_id, deployment_id)
        return ProvisioningWorkerResult.model_validate_json(path.read_text()) if path.exists() else None

    def cleanup(self, campaign_id: str, deployment_id: str) -> ProvisioningWorkerResult | None:
        """Forget the registration; the endpoint itself is the user's and is left running."""
        current = self.get_status(campaign_id, deployment_id)
        if current is None:
            return None
        deleted = current.model_copy(update={"status": DeploymentStatus.DELETED, "service_endpoint": None,
                                              "host_endpoint": None, "reason": None})
        deleted = ProvisioningWorkerResult.model_validate(deleted.model_dump())
        atomic_write(self._path(campaign_id, deployment_id), deleted.model_dump_json(indent=2))
        return deleted
