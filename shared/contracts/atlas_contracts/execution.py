"""Execution payloads for the local Compose milestone."""

from enum import Enum

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from .campaign import CampaignSpec
from .experiment import ExperimentSpec
from .provisioning import DeploymentStatus, ProvisioningWorkerResult


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------- input ----------

class ExecutionInput(_Model):
    """Execution data, not proof of authorization."""

    campaign_id: str = Field(min_length=1)
    experiment_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)

    campaign_spec: CampaignSpec
    experiment_spec: ExperimentSpec
    deployment: ProvisioningWorkerResult

    @model_validator(mode="after")
    def ready_deployment_matches_campaign(self) -> "ExecutionInput":
        if self.deployment.campaign_id != self.campaign_id:
            raise ValueError("Deployment belongs to another campaign")

        if self.deployment.status != DeploymentStatus.READY:
            raise ValueError("Execution requires a READY deployment")

        return self


# ---------- lifecycle ----------

class ExecutionStatus(str, Enum):
    SUBMITTED = "SUBMITTED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"


TERMINAL_STATUSES = {
    ExecutionStatus.SUCCEEDED,
    ExecutionStatus.FAILED,
    ExecutionStatus.TIMED_OUT,
    ExecutionStatus.CANCELLED,
}


class ExecutionHandle(_Model):
    campaign_id: str = Field(min_length=1)
    experiment_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)


# ---------- raw results ----------

class ExecutionArtifacts(_Model):
    """References to files in the artifact store.

    Optional because failed or cancelled runs may produce only some files.
    These references must not be treated as arbitrary filesystem access.
    """

    script: str | None = None
    summary: str | None = None
    raw_metrics: str | None = None
    stdout: str | None = None
    stderr: str | None = None


class RawExecutionResults(_Model):
    exit_code: int | None = None
    artifacts: ExecutionArtifacts = Field(
        default_factory=ExecutionArtifacts
    )
    # Durable copies of the same files (gs:// URIs), when the Executor uploaded them.
    # `artifacts` are paths in the harness's own run folder; these outlive it.
    remote_artifacts: ExecutionArtifacts | None = None
    aborted_by: str | None = None


class ExecutionRecord(_Model):
    request: ExecutionInput
    status: ExecutionStatus

    created_at: AwareDatetime
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None

    container_id: str | None = None
    result: RawExecutionResults | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def consistent_lifecycle(self) -> "ExecutionRecord":
        terminal = self.status in TERMINAL_STATUSES

        if terminal and self.finished_at is None:
            raise ValueError("Terminal status requires finished_at")

        if not terminal and self.finished_at is not None:
            raise ValueError("Active execution cannot have finished_at")

        if self.status == ExecutionStatus.RUNNING:
            if self.started_at is None:
                raise ValueError("RUNNING requires started_at")

        if self.started_at and self.started_at < self.created_at:
            raise ValueError("started_at cannot precede created_at")

        if self.finished_at:
            earliest = self.started_at or self.created_at
            if self.finished_at < earliest:
                raise ValueError("finished_at precedes execution")

        return self


class CancellationReceipt(_Model):
    run_id: str = Field(min_length=1)
    status: ExecutionStatus
    requested_at: AwareDatetime
