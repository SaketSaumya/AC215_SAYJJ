"""Planning contract definitions.

Placeholder: reconcile docs/design/contracts.md with open issues before adding models.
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


class PlanningContext(_Model):
    campaign_id: str = Field(min_length=1)
    campaign_spec: CampaignSpec
    iteration: int = Field(ge=1, strict=True)
    remaining_budget: RemainingBudget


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