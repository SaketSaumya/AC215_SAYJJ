"""Campaign state owned by the coordinator.

One CampaignRecord per campaign, holding everything the workflow and the public API need. Payloads coming from
agents and harness are kept as plain dicts so draft message changes never require a change here. The Postgres store
(shared/persistence) will map this record onto the tables in docs/design/database.md.
"""

from datetime import datetime
from atlas_contracts.campaign import Upload

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from atlas_coordinator.util import dig, new_id, utcnow
from atlas_coordinator.workflow.phases import Phase, Status, StopReason


class _Record(BaseModel):
    model_config = ConfigDict(extra="allow", validate_assignment=False)


class ChatMessage(_Record):
    role: str  # user | agent | system
    content: str
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)


class SpecVersion(_Record):
    """One resolved request: one CampaignSpec per campaign, sharing one target and one total budget."""

    version: int
    specs: list[dict[str, Any]]  # CampaignSpec dicts (shared/contracts/atlas_contracts/campaign.py)
    total_budget_usd: float | None = None
    field_sources: dict[str, Any] = Field(default_factory=dict)
    validation: dict[str, Any] | None = None
    approved_at: datetime | None = None
    approved_by: str | None = None


class RoundState(_Record):
    """Progress of one round: branch A (planning) and branch B (provisioning) run in parallel, then the run."""

    iteration: int
    attempt: int = 1  # run attempt of the experiment (retries keep the experiment, new run)
    planning: str = "PLANNING"  # see phases.PLANNING_STATES
    provisioning: str = "GENERATING"  # see phases.PROVISIONING_STATES
    experiment_id: str | None = None
    planner_stop_reason: str | None = None
    last_rejection: dict[str, Any] | None = None
    defer_until: datetime | None = None
    authorized_plan: dict[str, Any] | None = None
    run_id: str | None = None
    service: dict[str, Any] = Field(default_factory=dict)  # current_service when the round started (branch B)
    deployment_id: str = Field(default_factory=new_id)
    provision_attempt: int = 1
    provisioning_error: str | None = None
    provisioning_proposal: dict[str, Any] | None = None
    authorized_provisioning: dict[str, Any] | None = None
    deployment: dict[str, Any] | None = None  # latest worker reply
    deployment_created: bool = False
    deployment_cleaned: bool = False
    service_endpoint: str | None = None  # Docker-network address the executor uses
    host_endpoint: str | None = None  # laptop address, for humans
    run_submitted: bool = False
    run_result: dict[str, Any] | None = None
    started_at: datetime = Field(default_factory=utcnow)
    joined_at: datetime | None = None


class ExperimentRecord(_Record):
    id: str = Field(default_factory=new_id)
    iteration: int
    status: str = "PROPOSED"  # PROPOSED | AUTHORIZED | RUNNING | FINISHED | FAILED | CANCELLED
    spec: dict[str, Any]
    justification: dict[str, Any] | None = None
    policy_decisions: list[dict[str, Any]] = Field(default_factory=list)
    run_ids: list[str] = Field(default_factory=list)
    runs: list[dict[str, Any]] = Field(default_factory=list)
    evidence: dict[str, Any] | None = None
    feedback: dict[str, Any] | None = None
    analysis: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=utcnow)


class CampaignRecord(_Record):
    """One campaign. Before approval it also carries the request conversation (understanding, validation); on
    approval of a request with several specs it becomes campaign 0 and siblings are created for the others."""

    id: str = Field(default_factory=new_id)
    owner_id: str
    session_id: str = Field(default_factory=new_id)  # one conversation; key of the RequestDraft
    campaign_index: int = 0  # which spec of the approved request this campaign runs
    related_campaign_ids: list[str] = Field(default_factory=list)  # other campaigns from the same request
    title: str = ""
    status: Status = Status.ACTIVE
    phase: Phase = Phase.UNDERSTANDING
    stop_reason: StopReason | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None

    upload: Upload | None = None
    upload_id: str | None = None

    # request understanding
    intent: str = ""
    pending_spec: dict[str, Any] | None = None  # the user's JSON for the next understanding round
    understanding_round: int = 0
    draft: dict[str, Any] | None = None
    pending_questions: list[str] = Field(default_factory=list)
    messages: list[ChatMessage] = Field(default_factory=list)

    # specification and approval
    spec_versions: list[SpecVersion] = Field(default_factory=list)
    approved_spec_version: int | None = None
    current_service: dict[str, Any] = Field(default_factory=dict)
    remaining_budget: dict[str, Any] = Field(default_factory=dict)

    # rounds and results
    iteration: int = 0
    round: RoundState | None = None
    rounds: list[RoundState] = Field(default_factory=list)
    experiments: dict[str, ExperimentRecord] = Field(default_factory=dict)
    planning_results: list[dict[str, Any]] = Field(default_factory=list)
    deployments: list[dict[str, Any]] = Field(default_factory=list)
    stop_decisions: list[dict[str, Any]] = Field(default_factory=list)
    agent_calls: list[dict[str, Any]] = Field(default_factory=list)
    report: dict[str, Any] | None = None

    # control
    consecutive_replans: int = 0
    consecutive_failed_experiments: int = 0
    stop_requested_at: datetime | None = None
    stop_request_reason: str | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    next_run_at: datetime = Field(default_factory=utcnow)
    row_version: int = 0
    transient_failures: int = 0
    last_error: str | None = None

    @property
    def latest_spec(self) -> SpecVersion | None:
        return self.spec_versions[-1] if self.spec_versions else None

    @property
    def approved_spec(self) -> SpecVersion | None:
        for version in self.spec_versions:
            if version.version == self.approved_spec_version:
                return version
        return None

    @property
    def spec(self) -> dict[str, Any]:
        """This campaign's CampaignSpec: from the approved version, or the latest one before approval."""
        version = self.approved_spec or self.latest_spec
        if version is None or not version.specs:
            return {}
        return version.specs[min(self.campaign_index, len(version.specs) - 1)]

    def spec_value(self, path: str, default: Any = None) -> Any:
        return dig(self.spec, path, default)

    def add_message(self, role: str, content: str, **data: Any) -> None:
        self.messages.append(ChatMessage(role=role, content=content, data=data))
