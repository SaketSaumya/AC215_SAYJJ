"""Messages exchanged with agents-service and harness-service.

Two kinds:

- **Agreed contracts** (Request Understanding, Request Validator, Provisioning) are imported from the shared library
  `shared/contracts/atlas_contracts` and used exactly as their owners defined them. Change those in the shared
  library together with the owner, never here.
- **Drafts** (planning, policy, execution, evidence, analysis) are still defined here and deliberately lenient:
  extra fields are accepted and kept, and most fields are optional, so the owners can change shapes freely. When an
  owner publishes the contract in shared/contracts, import it here and delete the draft.

To change where or how a message is sent (route, timeout, retries, idempotency key), edit operations.py. To change a
stub reply, edit clients/stubs.py.
"""

from typing import Any

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.provisioning import (
    AuthorizedProvisioning,
    DeploymentStatus,
    ProvisioningContext,
    ProvisioningResult,
    ProvisioningStatus,
    ProvisioningWorkerResult,
    ServiceResources,
)
from atlas_contracts.request import (
    CampaignRequest,
    CampaignValidationResult,
    RequestDraft,
    RequestUnderstandingResult,
    UnderstandingStatus,
    ValidationStatus,
)
from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    # agreed (shared/contracts)
    "AuthorizedProvisioning",
    "CampaignRequest",
    "CampaignSpec",
    "CampaignValidationResult",
    "DeploymentStatus",
    "ProvisioningContext",
    "ProvisioningResult",
    "ProvisioningStatus",
    "ProvisioningWorkerResult",
    "RequestDraft",
    "RequestUnderstandingResult",
    "ServiceResources",
    "UnderstandingStatus",
    "ValidationStatus",
]


class Message(BaseModel):
    """Base for draft messages: unknown fields are accepted and round-tripped."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)


class AgentReply(Message):
    """Agent replies may report model usage, which the coordinator records (agents never write the database)."""

    usage: list[dict[str, Any]] = Field(default_factory=list)


# --- HTTP request bodies wrapping agreed Python signatures ------------------------------------------------------


class ValidationRequest(Message):
    """Body for RequestValidator.validate(request_id, user_id, specs, total_budget_usd)."""

    request_id: str
    user_id: str
    specs: list[dict[str, Any]]
    total_budget_usd: float | None = None


class AuthorizeProvisioningRequest(Message):
    """Body for ProvisioningWorker.authorize(context, proposal): the worker's independent manifest validation."""

    context: dict[str, Any]  # ProvisioningContext
    proposal: dict[str, Any]  # ProvisioningResult


# --- DRAFT: agents-service ---------------------------------------------------------------------------------------


class PlanningRequest(Message):
    campaign: dict[str, Any]  # campaign view: spec, state, current_service, summarized history with feedback
    last_rejection: dict[str, Any] | None = None


class PlanningReply(AgentReply):
    type: str  # PROPOSE | STOP | FAILED
    proposal: dict[str, Any] | None = None  # ExperimentSpec
    justification: dict[str, Any] | None = None
    reason: str | None = None  # STOP or FAILED reason
    critique: dict[str, Any] | None = None


class AnalysisRequest(Message):
    campaign_id: str
    campaign_spec: dict[str, Any]
    latest_evidence: dict[str, Any] | None = None


class AnalysisReply(AgentReply):
    feedback: dict[str, Any] = Field(default_factory=dict)  # findings, hypotheses, recommendations
    referenced_experiment_ids: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


# --- DRAFT: harness-service --------------------------------------------------------------------------------------


class PolicyRequest(Message):
    experiment_id: str
    attempt: int = 1
    experiment_spec: dict[str, Any]
    campaign_spec: dict[str, Any]
    campaign_state: dict[str, Any] = Field(default_factory=dict)
    current_concurrency: int = 0


class PolicyReply(Message):
    status: str  # APPROVED | REJECTED | DEFERRED
    reason: str | None = None
    violations: list[str] = Field(default_factory=list)
    authorized_plan: dict[str, Any] | None = None  # includes run_id and the authorization
    retry_after_seconds: float | None = None


class RunRequest(Message):
    run_id: str
    plan: dict[str, Any]  # AuthorizedPlan
    target_endpoint: str


class RunReply(Message):
    run_id: str | None = None
    status: str = "SUBMITTED"  # SUBMITTED | RUNNING | SUCCEEDED | FAILED | TIMED_OUT | CANCELLED
    result: dict[str, Any] | None = None  # RawExecutionResults once final
    retryable: bool = False


class CancelRequest(Message):
    reason: str = "user_stop"


class EvidenceRequest(Message):
    campaign_id: str
    experiment_id: str
    run_id: str
    execution_result: dict[str, Any]  # RunReply / ExecutionRecord
    experiment_spec: dict[str, Any]
    campaign_spec: dict[str, Any]


class EvidenceReply(Message):
    """ExperimentEvidence. Execution status, quality and SLO results are separate fields."""

    experiment_id: str | None = None
    run_id: str | None = None
    execution_status: str | None = None
    quality: dict[str, Any] = Field(default_factory=lambda: {"status": "INVALID", "issues": []})
    slo_results: list[dict[str, Any]] = Field(default_factory=list)
    offered_rps: float | None = None
    achieved_rps: float | None = None
    metrics: list[dict[str, Any]] = Field(default_factory=list)


class OrphanCleanupRequest(Message):
    active_campaign_ids: list[str] = Field(default_factory=list)


class OrphanCleanupReply(Message):
    deleted: int = 0
