"""CampaignSpec: the shared contract produced by Request Understanding and
checked by the Request Validator.

The model only enforces types; cross-field rules (e.g. an endpoint target
needs a url) are checked by the Request Validator so they can be reported
as BLOCKED issues instead of raising.
"""

import re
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

    @field_validator("health_path")
    @classmethod
    def _relative_health_path(cls, value: str | None) -> str | None:
        """The health check is sent to the target's own origin, so the path must not be able to change the host:
        "@other-host/x", "//other-host" or "\\other-host" would. "health" is read as "/health"."""
        if value is None:
            return None
        value = value.strip()
        if re.match(r"[A-Za-z0-9]", value) and "://" not in value:
            value = "/" + value
        if not _HEALTH_PATH.fullmatch(value):
            raise ValueError("health_path must be a relative path beginning with one slash, such as /health")
        return value


_HEALTH_PATH = re.compile(r"/(?![/\\])[^\s\x00-\x1f#\\]{0,500}")


# ---------- objective ----------

class ObjectiveType(str, Enum):
    PERFORMANCE_CHARACTERIZATION = "performance_characterization"
    CAPACITY_ESTIMATION = "capacity_estimation"
    BOTTLENECK_DIAGNOSIS = "bottleneck_diagnosis"
    FLOW_VERIFICATION = "flow_verification"  # can a user journey (spec.flow) be completed? See atlas_contracts.flow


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


# ---------- user flow ----------
# A user journey across API calls, checked end to end (objective flow_verification). Cross-field rules (variables
# saved before use, limits against the platform) are checked by the Request Validator: see atlas_contracts.flow.

FLOW_VARIABLE = r"^[A-Za-z_][A-Za-z0-9_]{0,39}$"
JSON_PATH = r"^\$(\.[A-Za-z_][A-Za-z0-9_-]*|\[\d{1,4}\])*$"  # $.pizza.id, $.items[0].name


class FlowCheckOp(str, Enum):
    EXISTS = "exists"
    EQUALS = "equals"
    NOT_EMPTY = "not_empty"
    CONTAINS = "contains"


class FlowCheck(_Model):
    """A check on the JSON response: `path` is a small JSONPath ($.a.b[0])."""
    path: str = Field(pattern=JSON_PATH, max_length=200)
    op: FlowCheckOp
    value: Any | None = None  # for equals and contains


class FlowExpect(_Model):
    status: int | None = Field(default=None, ge=100, le=599)  # None: any 2xx
    checks: list[FlowCheck] = Field(default_factory=list, max_length=10)
    max_latency_ms: int | None = Field(default=None, gt=0, le=60_000)


class FlowStep(_Model):
    """One request of the journey. `{{name}}` in the path, header values and body is replaced by an input or a
    value saved by an earlier step; a body string that is exactly `{{name}}` keeps the value's JSON type."""
    name: str = Field(min_length=1, max_length=60)
    method: HttpMethod
    path: str = Field(min_length=1, max_length=500)
    headers: dict[str, str] = {}
    body: Any | None = None
    expect: FlowExpect = FlowExpect()
    extract: dict[str, str] = {}  # variable name -> JSON path in this step's response


class FlowInput(_Model):
    """A named value for the steps, such as a test username. Secret values are masked in API responses and
    reports, never sent to a model, and reach the load generator as an environment variable."""
    name: str = Field(pattern=FLOW_VARIABLE)
    value: str = Field(max_length=2000)
    secret: bool = False


class FlowRun(_Model):
    """How many simulated users go through the journey, how often, and what share must complete it."""
    users: int = Field(default=1, ge=1, le=1000)
    journeys_per_user: int = Field(default=3, ge=1, le=1000)
    pass_threshold: float = Field(default=1.0, ge=0.5, le=1.0)
    max_duration_sec: int = Field(default=300, ge=10, le=1800)


class UserFlow(_Model):
    name: str = Field(default="User flow", min_length=1, max_length=80)
    inputs: list[FlowInput] = Field(default_factory=list, max_length=20)
    steps: list[FlowStep] = Field(min_length=1, max_length=10)
    run: FlowRun = FlowRun()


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
    workload: Workload  # for flow_verification: the journey's first request
    constraints: Constraints
    flow: UserFlow | None = None  # objective flow_verification only
    notes: str = ""   # context from the intent that has no field
