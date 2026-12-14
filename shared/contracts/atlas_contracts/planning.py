"""Planning contract definitions.

Reserved contract module; active models are defined in the other atlas_contracts modules.
"""

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

from .campaign import CampaignSpec
from .experiment import ExperimentSpec


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------- input ----------

class RemainingBudget(_Model):
    """Current available budget supplied by the Coordinator."""
    experiments: int = Field(ge=0, strict=True)
    runtime_seconds: int = Field(ge=0, strict=True)
    cost_usd: float = Field(ge=0, allow_inf_nan=False)


class SloOutcome(_Model):
    """One SLO check of an earlier experiment, as the Result Processor evaluated it."""
    slo: str = Field(min_length=1)          # e.g. "p95_latency_ms", "max_error_rate"
    limit: float
    observed: float
    status: Literal["PASS", "FAIL"]


class ExperimentSummary(_Model):
    """One earlier experiment of this campaign, read from the evidence store.

    Compact on purpose (engineered context): the proposal, how policy treated it,
    what was measured and what the Result Analysis Agent concluded.
    """
    experiment_id: str = Field(min_length=1)
    iteration: int = Field(ge=1)
    status: Literal[
        "PROPOSED", "AUTHORIZED", "RUNNING", "FINISHED", "FAILED", "REJECTED", "CANCELLED"
    ]
    proposal: ExperimentSpec
    rejection: str | None = None            # Policy Validator reason when REJECTED
    quality: Literal["VALID", "PARTIAL", "INVALID"] | None = None
    offered_rps: float | None = None
    achieved_rps: float | None = None
    p95_latency_ms: float | None = None
    error_rate: float | None = None
    slo_results: list[SloOutcome] = Field(default_factory=list)
    slo_passed: bool | None = None          # None: not measured or no SLO evaluated
    # HTTP status -> requests in the measurement phase; mostly 4xx means the request itself is wrong
    status_codes: dict[str, int] = Field(default_factory=dict)
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class PlanningContext(_Model):
    campaign_id: str = Field(min_length=1)
    campaign_spec: CampaignSpec
    iteration: int = Field(ge=1, strict=True)
    remaining_budget: RemainingBudget
    # Earlier experiments of this campaign, oldest first, from the evidence store
    # (MongoDB, written by the Coordinator). Empty in the first round.
    history: list[ExperimentSummary] = Field(default_factory=list)


# ---------- reasoning and review ----------

class Justification(_Model):
    rationale: str = Field(min_length=1)


class Critique(_Model):
    verdict: Literal["PASS", "REVISE", "REJECT"]
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


# ---------- decisions and results ----------

StopReason = Literal[
    "OBJECTIVE_REACHED",
    "BUDGET_EXHAUSTED",
    "NO_FEASIBLE_EXPERIMENT",
    "INSUFFICIENT_INFORMATION",
]


class ProposeResult(_Model):
    type: Literal["PROPOSE"] = "PROPOSE"
    proposal: ExperimentSpec
    justification: Justification


class StopResult(_Model):
    type: Literal["STOP"] = "STOP"
    reason: StopReason
    justification: Justification


class PlanningFailedResult(_Model):
    type: Literal["FAILED"] = "FAILED"
    reason: Literal[
        "REVIEW_REJECTED",
        "REVISION_LIMIT_REACHED",
        "MODEL_ERROR",
        "INVALID_MODEL_OUTPUT",
        "TIMEOUT",
    ]
    message: str = Field(min_length=1)
    critique: Critique | None = None


# Planner/reviser can propose an experiment or recommend stopping.
PlanningDecision = Annotated[
    ProposeResult | StopResult,
    Field(discriminator="type"),
]

# The surrounding Python service can also report an invocation failure.
PlanningResult = Annotated[
    ProposeResult | StopResult | PlanningFailedResult,
    Field(discriminator="type"),
]
