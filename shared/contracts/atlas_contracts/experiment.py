"""V1 experiment proposals shared by planning, policy validation and execution.

Request details come from the approved CampaignSpec; deployment identity and
endpoint come from the coordinator. This payload is a proposal, not permission
to execute. Campaign limits and remaining budgets require separate checks.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LoadProfile(_Model):
    """One HTTP request per iteration, with sequential requests within each VU.

    The same offered rate applies during warm-up and measurement. Measurement
    excludes warm-up; both periods consume runtime budget. VU limits are not
    automatically a general HTTP concurrency guarantee (no batches in V1).
    """

    executor: Literal["constant-arrival-rate"] = "constant-arrival-rate"
    rate_rps: int = Field(gt=0, strict=True)
    duration_seconds: int = Field(gt=0, strict=True)
    warmup_seconds: int = Field(default=10, ge=0, strict=True)
    pre_allocated_vus: int = Field(gt=0, strict=True)
    max_vus: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def ordered_vu_limits(self) -> "LoadProfile":
        if self.pre_allocated_vus > self.max_vus:
            raise ValueError("pre_allocated_vus must not exceed max_vus")
        return self

    @property
    def total_duration_seconds(self) -> int:
        """Scheduled load duration; any shutdown grace must be bounded separately."""
        return self.warmup_seconds + self.duration_seconds


class ExperimentSpec(_Model):
    load: LoadProfile
    hypothesis: str = Field(min_length=1)

    @model_validator(mode="after")
    def meaningful_hypothesis(self) -> "ExperimentSpec":
        if not self.hypothesis.strip():
            raise ValueError("hypothesis must contain non-whitespace text")
        return self
