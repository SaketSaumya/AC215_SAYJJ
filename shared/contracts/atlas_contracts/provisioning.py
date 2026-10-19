"""Local Compose provisioning payloads shared by coordinator, agents and harness."""
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .campaign import CampaignSpec


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ServiceResources(_Model):
    cpu: float = Field(default=0.5, gt=0, allow_inf_nan=False, strict=True)
    memory_mb: int = Field(default=256, gt=0, strict=True)


class ProvisioningContext(_Model):
    campaign_id: str = Field(min_length=1, max_length=128)
    deployment_id: str = Field(min_length=1, max_length=128)
    campaign: CampaignSpec
    service: ServiceResources = Field(default_factory=ServiceResources)


class ProvisioningStatus(str, Enum):
    PROPOSE = "PROPOSE"
    FAILED = "FAILED"


class ProvisioningResult(_Model):
    campaign_id: str
    deployment_id: str
    status: ProvisioningStatus
    compose_yaml: str | None = None
    service_name: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def matches_status(self):
        if self.status == ProvisioningStatus.PROPOSE:
            if not self.compose_yaml or not self.service_name or self.reason:
                raise ValueError("PROPOSE requires YAML and service_name, without a failure reason")
        elif not self.reason or self.compose_yaml is not None or self.service_name is not None:
            raise ValueError("FAILED requires a reason and no proposal")
        return self


class AuthorizedProvisioning(_Model):
    # An internal validated handoff, not a cryptographic identity/permission token.
    backend: Literal["compose"] = "compose"
    context: ProvisioningContext
    compose_yaml: str = Field(min_length=1, max_length=65536)
    bundle_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class DeploymentStatus(str, Enum):
    DEPLOYING = "DEPLOYING"
    READY = "READY"
    FAILED = "FAILED"
    DELETED = "DELETED"


class ProvisioningWorkerResult(_Model):
    campaign_id: str
    deployment_id: str
    status: DeploymentStatus
    project_name: str
    service_name: str
    container_ids: list[str] = Field(default_factory=list)
    service_endpoint: str | None = None
    host_endpoint: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def matches_status(self):
        if self.status == DeploymentStatus.READY:
            if not self.service_endpoint or not self.host_endpoint or not self.container_ids or self.reason:
                raise ValueError("READY requires endpoints and container ids, without a failure reason")
        elif self.service_endpoint is not None or self.host_endpoint is not None:
            raise ValueError("Only READY may expose endpoints")
        if self.status == DeploymentStatus.FAILED and not self.reason:
            raise ValueError("FAILED requires a reason")
        if self.status == DeploymentStatus.DELETED and self.container_ids:
            raise ValueError("DELETED cannot contain live container ids")
        return self


class OrphanCleanupRequest(_Model):
    active_campaign_ids: list[str]  # authoritative coordinator inventory; required even when empty
    older_than_seconds: float = Field(default=3600, ge=300, allow_inf_nan=False)


class OrphanCleanupReply(_Model):
    deleted: int = 0
    failed: int = 0
    skipped: int = 0
