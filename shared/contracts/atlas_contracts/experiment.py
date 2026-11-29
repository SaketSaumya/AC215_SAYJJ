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

    # "per-vu-iterations" runs a user flow: max_vus users each complete `iterations` journeys, as fast as the
    # service answers, within duration_seconds (k6 maxDuration). rate_rps then only states the user count.
    executor: Literal["constant-arrival-rate", "per-vu-iterations"] = "constant-arrival-rate"
    rate_rps: int = Field(gt=0, strict=True)
    duration_seconds: int = Field(gt=0, strict=True)
    warmup_seconds: int = Field(default=10, ge=0, strict=True)
    pre_allocated_vus: int = Field(gt=0, strict=True)
    max_vus: int = Field(gt=0, strict=True)
    iterations: int | None = Field(default=None, gt=0, strict=True)  # journeys per user (per-vu-iterations)

    @model_validator(mode="after")
    def ordered_vu_limits(self) -> "LoadProfile":
        if self.pre_allocated_vus > self.max_vus:
            raise ValueError("pre_allocated_vus must not exceed max_vus")
        if self.executor == "per-vu-iterations":
            if self.iterations is None or self.warmup_seconds or self.pre_allocated_vus != self.max_vus:
                raise ValueError("per-vu-iterations needs iterations, no warm-up and a fixed number of users")
        elif self.iterations is not None:
            raise ValueError("iterations applies to per-vu-iterations only")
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
