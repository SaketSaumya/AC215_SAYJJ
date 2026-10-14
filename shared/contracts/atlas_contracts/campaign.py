"""CampaignSpec: the shared contract produced by Request Understanding and
checked by the Request Validator.

The model only enforces types; cross-field rules (e.g. an endpoint target
needs a url) are checked by the Request Validator so they can be reported
as BLOCKED issues instead of raising.
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------- target ----------

class TargetType(str, Enum):
    ENDPOINT = "endpoint"
    DOCKER_IMAGE = "docker_image"
    GIT_REPO = "git_repo"


class Target(_Model):
    type: TargetType
    url: str | None = None
    image: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    health_path: str | None = None
    env: dict[str, str] = {}


# ---------- objective ----------

class ObjectiveType(str, Enum):
    PERFORMANCE_CHARACTERIZATION = "performance_characterization"
    CAPACITY_ESTIMATION = "capacity_estimation"
    BOTTLENECK_DIAGNOSIS = "bottleneck_diagnosis"


class Objective(_Model):
    type: ObjectiveType


class SLO(_Model):
    """Pass criteria. At least one is required for capacity_estimation."""
    p95_latency_ms: float | None = Field(default=None, gt=0)
    p99_latency_ms: float | None = Field(default=None, gt=0)
    max_error_rate: float | None = Field(default=None, ge=0, le=1)

    def is_empty(self) -> bool:
        return all(v is None for v in (self.p95_latency_ms, self.p99_latency_ms, self.max_error_rate))


# ---------- workload ----------

class HttpMethod(str, Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class Workload(_Model):
    """The request the load generator sends."""
    method: HttpMethod
    path: str
    headers: dict[str, str] = {}
    body: Any | None = None
    target_rps: int | None = Field(default=None, gt=0)  # fixed load, for performance_characterization


# ---------- constraints ----------

class BudgetLimits(_Model):
    max_experiments: int = Field(gt=0)
    max_total_runtime_sec: int = Field(gt=0)
    max_cost_usd: float = Field(ge=0)


class ExecutionLimits(_Model):
    max_rps: int = Field(gt=0)
    max_concurrency: int = Field(gt=0)
    max_experiment_duration_sec: int = Field(gt=0)


class Constraints(_Model):
    budget: BudgetLimits
    execution: ExecutionLimits


# ---------- top level ----------

class CampaignSpec(_Model):
    target: Target
    objective: Objective
    slo: SLO = SLO()
    workload: Workload
    constraints: Constraints
    notes: str = ""   # context from the intent that has no field