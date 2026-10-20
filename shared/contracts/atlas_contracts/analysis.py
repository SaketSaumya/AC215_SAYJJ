"""Analysis messages shared by agents-service and the Coordinator.

Evidence remains a dictionary until the Processor's evidence contract is agreed;
do not invent a second, incompatible evidence schema inside the analysis agent.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .campaign import CampaignSpec

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ExperimentId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class AnalysisContext(_Model):
    campaign_id: ExperimentId
    campaign_spec: CampaignSpec
    latest_evidence: dict[str, Any] | None = None

    @model_validator(mode="after")
    def matching_campaign(self):
        if self.latest_evidence and self.latest_evidence.get("campaign_id") not in (None, self.campaign_id):
            raise ValueError("latest_evidence belongs to another campaign")
        return self


class ExperimentFeedback(_Model):
    findings: list[Text] = Field(default_factory=list, max_length=20)
    hypotheses: list[Text] = Field(default_factory=list, max_length=20)
    recommendations: list[Text] = Field(default_factory=list, max_length=20)


class AnalysisContent(_Model):
    """Model-authored content only; status, mode and usage come from Python."""

    feedback: ExperimentFeedback
    referenced_experiment_ids: list[ExperimentId] = Field(default_factory=list, max_length=50)
    uncertainties: list[Text] = Field(default_factory=list, max_length=20)


class AnalysisResult(AnalysisContent):
    # Preserve the Coordinator's existing forward-compatible reply metadata.
    # Gemini output itself uses the stricter AnalysisContent schema above.
    model_config = ConfigDict(extra="allow", frozen=True, allow_inf_nan=False)
    # Defaults allow existing Coordinator stubs to use the same result contract.
    status: Literal["SUCCEEDED", "FAILED", "SKIPPED"] = "SUCCEEDED"
    mode: Literal["gemini", "rules", "stub"] = "stub"
    reason: (
        Literal[
            "NO_USABLE_EVIDENCE",
            "HISTORY_UNAVAILABLE",
            "TIMEOUT",
            "MODEL_ERROR",
            "INVALID_MODEL_OUTPUT",
            "UNKNOWN_REFERENCES",
            "TOKEN_BUDGET_EXHAUSTED",
        ]
        | None
    ) = None
    usage: list[dict[str, Any]] = Field(default_factory=list)
