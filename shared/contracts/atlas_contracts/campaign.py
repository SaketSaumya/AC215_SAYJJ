"""CampaignSpec: the shared contract produced by Request Understanding and
checked by the Request Validator.

The model only enforces types; cross-field rules (e.g. an endpoint target
needs a url) are checked by the Request Validator so they can be reported
as BLOCKED issues instead of raising.
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------- target ----------

class TargetType(str, Enum):
    ENDPOINT = "endpoint"
    DOCKER_IMAGE = "docker_image"
    GIT_REPO = "git_repo"


class UploadKind(str, Enum):
    IMAGE_TAR = "image_tar"
    DOCKERFILE_ZIP = "dockerfile_zip"


class Upload(_Model):
    """A file the user uploaded for a docker_image target. The Coordinator stores it
    and passes its location; it never comes from the LLM."""
    kind: UploadKind
    path: str = Field(min_length=1)
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class GitSource(_Model):
    """A public Git repository to build a docker_image target from. Provisioning clones `ref` (a branch, tag or
    commit; the default branch when omitted) and builds the Dockerfile at the repository's top level."""
    url: str = Field(max_length=500, pattern=r"^https://[A-Za-z0-9.-]+(:\d{1,5})?/[A-Za-z0-9._~/-]+$")
    ref: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")

    @field_validator("url", "ref")
    @classmethod
    def _no_parent_segments(cls, value: str | None) -> str | None:
        if value is not None and ".." in value:
            raise ValueError("must not contain '..'")
        return value


class Target(_Model):
    type: TargetType
    url: str | None = None
    image: str | None = None
    upload: Upload | None = None
    git: GitSource | None = None  # docker_image built from source; exclusive with image and upload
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