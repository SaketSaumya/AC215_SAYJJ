# Contracts

Every component exchanges typed Pydantic models from the shared library `shared/contracts/atlas_contracts/`. Between containers, the same models are the JSON request and response bodies of the internal HTTP APIs ([api.md](api.md#internal-service-apis-draft)). This document is the source of truth for them. It adopts the **names and shapes from the team's design document** and fills in what that document leaves open or marks as TBD. Each addition is marked **(added)**, and the questions it raises are in [open-issues.md](open-issues.md). The scaffolding implements exactly what is written here. Owners refine their own sections in their LLDs, following the change process in section 14.

> **Implemented contracts (2026-10-16).** The request, validation and campaign contracts (Remi) and the provisioning contracts (Akul) now live as code in `shared/contracts/atlas_contracts/` (`campaign.py`, `request.py`, `provisioning.py`, `compose.py`), documented in [lld/request.md](lld/request.md) and [lld/provisioning.md](lld/provisioning.md). **Where they differ from sections 3, 4 and 8 below, the code is the source of truth**: for example `CampaignSpec` has a flat `slo` and a single `workload`, `specs` is a list, and provisioning uses Docker Compose. The other sections remain drafts until their owners publish code.

## Conventions

| Topic | Rule |
|---|---|
| IDs | `str` holding a UUID4, as in the team schema: `campaign_id`, `experiment_id`, `run_id`, `decision_id`. A **run** is one attempt to execute an experiment; retries create a new run of the same experiment |
| Tagged results | The team's `type: A \| B` with `content: {A: …, B: …}` pattern becomes a Pydantic discriminated union: one model per case, each with a literal `type` field. JSON stays `{"type": "PROPOSE", …}` |
| Enums | Upper-case values, as in the team schema (`RESOLVED`, `APPROVED`, `VALID`) |
| Time | timezone-aware UTC `datetime`, ISO 8601 in JSON |
| Units | In field names, as in the team schema: `_seconds`, `_ms`, `_rps`, `_mib`, `_cores` |
| Models | `ConfigDict(extra="forbid", frozen=True)`; nothing is mutated in place |
| Versioning | `CampaignSpec.schema_version`; optional new fields are non-breaking |

## 1. Contract flow

```mermaid
flowchart LR
    CR["CampaignRequest<br/>+ RequestDraft"] --> RU(["Request Understanding"])
    RU --> RUR["RequestUnderstandingResult"]
    RUR -- "CampaignSpec" --> RV(["Request Validator"])
    RV --> CVR["CampaignValidationResult"]
    CVR -- "approved" --> ST{{"Coordinator: start parallel work"}}
    ST --> PC["PlanningContext"] --> PL(["Planning"])
    PL --> PR["PlanningResult<br/>ExperimentSpec"]
    PR --> PCI["PolicyCheckInput"] --> PV(["Policy Validator"])
    PV --> PD["PolicyDecision<br/>AuthorizedPlan"]
    ST --> PXC["ProvisioningContext<br/>current ServiceConfig"] --> PA(["Provisioning Agent"])
    PA --> PRS["ProvisioningResult<br/>manifests"]
    PRS --> DV(["Manifest validation"])
    DV --> DVR["DeploymentValidationResult<br/>AuthorizedProvisioning"]
    DVR --> PW(["Provisioning Worker"])
    PW --> PWR["ProvisioningWorkerResult<br/>READY endpoint"]
    PD --> J{{"Coordinator: wait for both"}}
    PWR --> J
    J --> EX(["Executor"])
    EX --> ER["ExecutionRecord<br/>RawExecutionResults"]
    ER --> RPI["ResultProcessingInput"] --> RP(["Result Processor"])
    RP --> EV["ExperimentEvidence"]
    EV --> AC["AnalysisContext"] --> AN(["Result Analysis"])
    AN --> AR["AnalysisResult<br/>ExperimentFeedback"]
    AR --> SE(["Coordinator: stop or continue"]) --> SD["StopDecision"]
    SD -- "CONTINUE" --> ST
    SD -- "STOP" --> FR["FinalReport"]
```

## 2. Utility types (`contracts/common.py`)

```python
class MetricName(StrEnum):            # (added) the team schema only had latency percentiles
    LATENCY = "LATENCY"
    THROUGHPUT = "THROUGHPUT"
    ERROR_RATE = "ERROR_RATE"
    CPU = "CPU"
    MEMORY = "MEMORY"

class Metric(BaseModel):
    type: Literal["p50", "p90", "p95", "p99", "avg", "max", "rate"]   # team: p90 | p95 | p99, extended
    value: float
    name: MetricName = MetricName.LATENCY      # (added)
    unit: Literal["ms", "rps", "ratio", "cores", "mib"] = "ms"   # (added)

class SLO(BaseModel):                  # (added) referenced by the team schema, not defined there
    name: MetricName                   # e.g. LATENCY
    type: Literal["p50", "p90", "p95", "p99", "avg", "max", "rate"]   # e.g. p95
    max_value: float                   # e.g. 300 (ms), or 0.01 for ERROR_RATE
    unit: Literal["ms", "rps", "ratio", "cores", "mib"]

class Money(BaseModel):                # (added)
    amount: Decimal
    currency: Literal["USD"] = "USD"

class Artifact(BaseModel):
    type: Literal["TEXT", "JSON", "ZIP", "YAML"]   # YAML (added) for manifests
    link: str                          # gs://… or file://…

class Quality(BaseModel):
    status: Literal["VALID", "PARTIAL", "INVALID"]
    issues: list[str] = []             # e.g. "generator_limited", "too_few_samples"
    retryable: bool = False            # (added) INVALID result worth re-running as is

class Reference(BaseModel):            # citation: a document chunk or an experiment
    kind: Literal["DOCUMENT", "EXPERIMENT"]
    id: str                            # doc chunk id or experiment_id
    title: str | None = None
    link: str | None = None

class Justification(BaseModel):
    rationale: str
    references: list[Reference] | None = None

class ServiceConfig(BaseModel):        # (added) resources for the service under test
    cpu_cores: float | None = None     # None = not specified
    memory_mib: int | None = None
    replicas: int | None = None
    port: int | None = None
    health_path: str | None = None
```

## 3. Campaign (`contracts/campaign.py`)

From the team schema, with additions marked.

```python
class BudgetLimits(BaseModel):
    max_experiments: int
    max_total_runtime_seconds: int
    max_cost: Money | None = None
    max_llm_tokens: int | None = None          # (added) token budget per campaign

class ExecutionLimits(BaseModel):
    max_rps: float
    max_concurrency: int                        # k6 virtual users
    max_experiment_duration_seconds: int

class EnvironmentConstraints(BaseModel):        # (added) undefined in the team schema
    min_cpu_cores: float
    max_cpu_cores: float
    min_memory_mib: int
    max_memory_mib: int
    max_replicas: int = 1

class CampaignTarget(BaseModel):
    type: Literal["ENDPOINT", "REPOSITORY", "IMAGE"]   # current scope: IMAGE (Docker image); others UNSUPPORTED
    link: str                                   # image reference (later: repository or endpoint URL)
    service: ServiceConfig = ServiceConfig()    # (added) user-specified config; overrides the planner

class EndpointSpec(BaseModel):                  # (added) the team schema has no request mix
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str                                   # "/api/pizza"
    weight: float = 1.0
    headers: dict[str, str] = {}
    body: dict[str, Any] | None = None

class Workload(BaseModel):                      # (added) what requests k6 sends
    endpoints: list[EndpointSpec]
    request_timeout_ms: int = 5000

class CharacterizationConfig(BaseModel):
    type: Literal["CHARACTERIZATION"] = "CHARACTERIZATION"
    workload: float                             # target load in rps (team: workload: float)
    duration_secs: float
    metrics: list[Metric]                       # which metrics to report, e.g. [p95, p99]
    additional_workloads: list[float] = []      # (added) more load levels to cover

class CapacityConfig(BaseModel):
    type: Literal["CAPACITY"] = "CAPACITY"
    slo: list[SLO]
    precision: float = 0.10                     # (added) stop when (upper - lower) / lower <= precision
    min_valid_experiments: int = 3              # (added)

class DiagnosisConfig(BaseModel):
    type: Literal["DIAGNOSIS"] = "DIAGNOSIS"
    description: str
    hypothesis: list[str]

class CampaignObjective(BaseModel):
    type: Literal["CHARACTERIZATION", "CAPACITY", "DIAGNOSIS"]
    configuration: Annotated[CharacterizationConfig | CapacityConfig | DiagnosisConfig,
                             Field(discriminator="type")]

class CampaignConstraints(BaseModel):
    budgets: BudgetLimits
    execution: ExecutionLimits
    environment: EnvironmentConstraints

class CampaignSpec(BaseModel):
    schema_version: Literal["1"] = "1"          # (added)
    target: CampaignTarget
    objective: CampaignObjective
    constraints: CampaignConstraints
    workload: Workload                          # (added)
    defaults_applied: list[str] = []            # (added) fields filled with documented defaults

class Budget(BaseModel):                        # remaining budget (team: Budget, undefined)
    experiments: int
    runtime_seconds: int
    cost: Money | None = None
    llm_tokens: int | None = None

class CampaignState(BaseModel):
    status: Literal["ACTIVE", "FINISHED", "FAILED", "CANCELLED"]   # team (CANCLED typo fixed)
    remaining_budget: Budget
    phase: "CampaignPhase"                      # (added) detailed Coordinator state, coordinator.md
    iteration: int = 0                          # (added)
    current_service: ServiceConfig              # (added) configuration branch B deploys this round
    round: "RoundState | None" = None           # (added) progress of the two parallel branches
    stop_reason: "StopReason | None" = None     # (added)

class Campaign(BaseModel):
    campaign_id: str
    owner_id: str                               # (added) multi-user
    campaign_spec: CampaignSpec
    campaign_state: CampaignState
    campaign_history: list["Experiment"]        # summarized for agent context, see agents.md
```

**Configuration precedence.** Any `CampaignTarget.service` field the user set is fixed for the whole campaign. The Request Validator fills the other fields with documented defaults within `EnvironmentConstraints`; the result is the first `current_service`. Provisioning uses `current_service` independently of the current planning run. The planner may request a change (`ExperimentSpec.service_change`) for unset fields only; once the Policy Validator approves it, it applies **from the next round on**. The Request Validator rejects user values outside the platform limits, and the Policy Validator rejects a change to a user-set value (`USER_CONFIG_OVERRIDDEN`).

```python
class RoundState(BaseModel):                    # (added) one per iteration
    iteration: int
    planning: Literal["PLANNING", "POLICY_CHECK", "DEFERRED", "AUTHORIZED", "STOPPED", "FAILED"]
    provisioning: Literal["GENERATING", "VALIDATING", "DEPLOYING", "READY", "FAILED", "CANCELLED"]
    experiment_id: str | None = None
    deployment_id: str | None = None
    run_id: str | None = None
    provision_attempt: int = 1
```

## 4. Request understanding and validation (`contracts/request.py`), owner Jiaqing (Remi)

```python
class CampaignRequest(BaseModel):
    campaign_id: str
    owner_id: str
    round: int                                  # 1, 2, 3
    intent: str = ""                            # natural language for this round
    spec: dict[str, Any] | None = None          # partial JSON for this round
    draft: "RequestDraft | None" = None         # loaded by the Coordinator (plain code)

class RequestDraft(BaseModel):                  # persisted by the Coordinator between rounds
    campaign_id: str
    round: int
    fields: dict[str, Any]                      # values extracted so far (partial CampaignSpec)
    missing: list[str]                          # dotted paths still required
    questions_asked: list[str]

class ResolvedResult(BaseModel):
    type: Literal["RESOLVED"] = "RESOLVED"
    spec: CampaignSpec                          # documented defaults listed in spec.defaults_applied

class IncompleteResult(BaseModel):
    type: Literal["INCOMPLETE"] = "INCOMPLETE"
    questions: list[str]
    draft: RequestDraft                         # the Coordinator saves it

class UnsupportedResult(BaseModel):
    type: Literal["UNSUPPORTED"] = "UNSUPPORTED"
    reason: str                                 # e.g. "REPOSITORY targets are not supported yet",
                                                # "please resubmit a complete request" (round >= 3)

RequestUnderstandingResult = Annotated[ResolvedResult | IncompleteResult | UnsupportedResult,
                                       Field(discriminator="type")]
```

Precedence within a round: this round's JSON > this round's text > the draft. The agent extracts only what the user said; it never invents values, validates or authorizes. Missing required fields lead to questions. Documented defaults (for example warm-up length) are applied only to optional fields and listed in `defaults_applied`.

```python
class ValidationIssue(BaseModel):
    code: str                     # SCHEMA_INVALID, TARGET_NOT_ALLOWED, LIMIT_EXCEEDS_POLICY,
                                  # INFEASIBLE_WORKLOAD, CONFLICTING_CONSTRAINTS, SLO_REQUIRED,
                                  # IMAGE_NOT_FOUND, PORT_UNKNOWN, PRECEDENCE_VIOLATION
    field: str | None = None
    message: str

class CampaignValidationResult(BaseModel):
    type: Literal["ACCEPTED", "BLOCKED", "REJECTED"]
    issues: list[ValidationIssue] = []
    spec: CampaignSpec | None = None            # normalized when ACCEPTED (limits never raised)
    estimate: "ResourceEstimate | None" = None  # worst-case requests, runtime, cost

```

Validation covers schema, scope (Docker image target, supported objective), and authorization (image allowed for this user, limits within policy). It also checks that the image reference resolves, the port is known, and the service configuration fits the environment constraints. It fills the unset service fields with defaults. It does **not** require the service to be running: the Provisioning Worker waits for readiness.

## 5. Experiment (`contracts/experiment.py`)

```python
class LoadProfile(BaseModel):                   # (added) part of ExperimentSpec
    executor: Literal["constant-arrival-rate", "ramping-arrival-rate"]   # open-loop k6
    rate_rps: float | None = None
    stages: list[tuple[int, float]] = []        # (duration_seconds, target_rps)
    duration_seconds: int                       # measured part
    warmup_seconds: int = 10                    # excluded from evidence
    pre_allocated_vus: int
    max_vus: int
    endpoint_weights: dict[str, float] | None = None   # override, keyed "POST /api/pizza"

class ExperimentSpec(BaseModel):                # (added) empty in the team schema
    load: LoadProfile                           # the workload and experiment design
    hypothesis: str                             # what this experiment should reveal
    service_change: ServiceConfig | None = None # request a different configuration from the NEXT round on

class ExperimentEvidence(BaseModel):
    started_time: datetime
    ended_time: datetime
    experiment_spec: ExperimentSpec
    metrics: list[Metric]                       # latency percentiles, throughput, error rate, …
    logs: list[Artifact]
    artifacts: list[Artifact]
    quality: Quality
    resource_usage: "ResourceUsage | None"
    service: ServiceConfig                      # (added) configuration actually deployed
    experiment_id: str                          # (added)
    run_id: str                                 # (added)
    execution_status: "ExecutionStatus"         # (added) kept separate from quality
    slo_results: list["SloResult"] = []         # (added) placement was TBD in the team doc
    offered_rps: float                          # (added) explicit for estimates and charts
    achieved_rps: float | None = None           # (added)

class SloResult(BaseModel):                     # (added)
    slo: SLO
    observed: float | None
    status: Literal["PASS", "FAIL", "NOT_EVALUATED"]   # NOT_EVALUATED when quality is INVALID

class ResourceUsage(BaseModel):                 # (added) optional, from Prometheus
    cpu_cores_avg: float | None = None
    cpu_cores_max: float | None = None
    memory_mib_max: float | None = None
    generator_cpu_cores_max: float | None = None

class ExperimentFeedback(BaseModel):
    findings: list[str]
    hypotheses: list[str]                       # never treated as confirmed causes
    recommendations: list[str]

class Experiment(BaseModel):
    campaign_id: str
    experiment_id: str
    experiment_spec: ExperimentSpec
    status: Literal["PROPOSED", "AUTHORIZED", "RUNNING", "FINISHED", "FAILED", "CANCELLED"]
    evidences: ExperimentEvidence | None = None  # evidence of the latest run
    feedback: ExperimentFeedback | None = None
    iteration: int = 0                          # (added)
    run_ids: list[str] = []                     # (added) one per attempt
    justification: Justification | None = None  # (added) from the planner
```

## 6. Planning (`contracts/planning.py`), owner Lareina (Jiayu)

```python
class Critique(BaseModel):
    verdict: Literal["PASS", "REJECT", "REVISE"]
    issues: list[str] | None = None
    suggestions: list[str] | None = None

class PlanningContext(BaseModel):
    campaign: Campaign                          # spec, state (incl. current_service), budget, summarized history
    last_rejection: "PolicyDecision | None" = None   # (added) for replanning

class PlanningDecision(BaseModel):              # internal: planner and reviser output
    type: Literal["PROPOSE", "STOP"]
    proposal: ExperimentSpec | None = None
    stop_reason: Literal["OBJECTIVE_REACHED", "BUDGET_EXHAUSTED",
                         "NO_FEASIBLE_EXPERIMENT", "INSUFFICIENT_INFORMATION"] | None = None
    justification: Justification

class ProposeResult(BaseModel):
    type: Literal["PROPOSE"] = "PROPOSE"
    proposal: ExperimentSpec
    justification: Justification

class StopResult(BaseModel):
    type: Literal["STOP"] = "STOP"
    reason: Literal["OBJECTIVE_REACHED", "BUDGET_EXHAUSTED",
                    "NO_FEASIBLE_EXPERIMENT", "INSUFFICIENT_INFORMATION"]
    justification: Justification

class PlanningFailedResult(BaseModel):          # team: FAILED (missing from the type list)
    type: Literal["FAILED"] = "FAILED"
    reason: Literal["REVIEW_REJECTED", "REVISION_LIMIT_REACHED"]
    critique: Critique

PlanningResult = Annotated[ProposeResult | StopResult | PlanningFailedResult,
                           Field(discriminator="type")]
```

The planner → critic → reviser loop runs inside the Planning Agent with at most `max_revisions = 2` revisions, then `FAILED: REVISION_LIMIT_REACHED`.

## 7. Policy and authorization (`contracts/policy.py`), owner Yuanke

```python
class PlatformPolicy(BaseModel):                # config/platform_policy.yaml
    version: str
    allowed_image_prefixes: list[str]
    allowed_endpoints: list[str] = []           # ENDPOINT targets (allow-list)
    allowed_methods: list[str]
    max_rps: float
    max_concurrency: int
    max_experiment_duration_seconds: int
    max_campaign_runtime_seconds: int
    max_service: ServiceConfig                  # upper bounds for CPU, memory, replicas
    generator_resources: ServiceConfig          # given to each k6 Job
    max_concurrent_campaigns_per_user: int
    max_concurrent_runs_per_user: int
    max_concurrent_runs_total: int
    max_llm_tokens_per_campaign: int
    max_output_tokens_per_call: int
    max_run_attempts: int = 2
    max_replans: int = 3
    reservation_ttl_seconds: int = 900
    stop_grace_seconds: int = 30

class ResourceAvailability(BaseModel):          # (added) TBD in the team doc
    free_cpu_cores: float
    free_memory_mib: int
    active_runs_total: int
    active_runs_owner: int

class PolicyCheckInput(BaseModel):
    experiment_spec: ExperimentSpec
    campaign_spec: CampaignSpec
    campaign_state: CampaignState
    current_concurrency: int
    platform_policy: PlatformPolicy
    availability: ResourceAvailability          # (added)
    experiment_id: str                          # (added) for idempotency
    attempt: int                                # (added)

class ExecutionAuthorization(BaseModel):        # (added) undefined in the team doc
    decision_id: str
    policy_version: str
    approved_spec_version: int
    namespace: str                              # assigned by the Coordinator, never by an agent
    generator: ServiceConfig                    # resources of the k6 Job
    approved_service_change: ServiceConfig | None = None   # applies from the next round
    reservation_id: str                         # runtime, budget, generator, run slot
    expires_at: datetime                        # submit before this, or re-admit
    deadline_seconds: int                       # hard limit for the k6 Job

class AuthorizedPlan(BaseModel):
    experiment_id: str                          # (the team schema listed it twice)
    run_id: str                                 # (added) issued with the authorization
    experiment_spec: ExperimentSpec
    authorization: ExecutionAuthorization

class PolicyDecision(BaseModel):
    status: Literal["APPROVED", "REJECTED", "DEFERRED"]
    reason: str | None = None
    violations: list[str] = []                  # (added) machine-readable rule ids
    authorized_plan: AuthorizedPlan | None = None   # built by the Policy Validator on approval
    retry_after_seconds: int | None = None      # (added) when DEFERRED
```

`decide` is idempotent on `(experiment_id, attempt)`. The reservation (experiment count, runtime, generator CPU and memory, one run slot) is taken atomically with the decision and expires at `expires_at` unless the run starts. The **service's** CPU and memory are reserved separately, by manifest validation in branch B ([open issue 12](open-issues.md#12-resource-admission-for-the-parallel-provisioning-branch)).

## 8. Provisioning (`contracts/provisioning.py`), owner Akul

```python
class ProvisioningContext(BaseModel):
    campaign: Campaign
    namespace: str
    iteration: int                              # (added) replaces `experiment`: branch B runs before the
                                                # round's experiment exists (open issue 13)
    deployment_id: str                          # (added) names the objects; stable across retries
    image: str                                  # (added) the approved image
    service: ServiceConfig                      # (added) campaign.current_service for this round

class ProvisioningProposal(BaseModel):
    type: Literal["PROPOSE"] = "PROPOSE"
    deployment_yaml: str
    service_yaml: str
    service_name: str
    container_port: int
    justification: Justification

class ProvisioningIncomplete(BaseModel):
    type: Literal["INCOMPLETE"] = "INCOMPLETE"
    questions: list[str]

class ProvisioningFailed(BaseModel):
    type: Literal["FAILED"] = "FAILED"
    reason: str                                 # INVALID_CONTEXT, INVALID_MANIFESTS, GENERATION_OR_INSPECTION_FAILED
    issues: list[str]

ProvisioningResult = Annotated[ProvisioningProposal | ProvisioningIncomplete | ProvisioningFailed,
                               Field(discriminator="type")]

class DeploymentValidationResult(BaseModel):    # (added) manifest validation, step 7b (owner TBD)
    approved: bool
    issues: list[str] = []
    authorized_provisioning: "AuthorizedProvisioning | None" = None

class ProvisioningAuthorization(BaseModel):     # (added)
    validation_id: str
    policy_version: str
    image: str
    service: ServiceConfig                      # exact resources; reserved atomically
    reservation_id: str
    expires_at: datetime

class AuthorizedProvisioning(BaseModel):        # (added) the worker accepts only this
    deployment_id: str
    namespace: str
    manifests: Artifact                         # exact approved bundle in GCS
    bundle_sha256: str                          # the worker applies only this hash
    deployment_name: str                        # stable, derived from deployment_id
    service_name: str
    authorization: ProvisioningAuthorization

class ProvisioningWorkerResult(BaseModel):
    campaign_id: str
    experiment_id: str | None                   # team field; None in the parallel flow (open issue 13)
    deployment_id: str                          # (added)
    iteration: int                              # (added)
    namespace: str
    deployment_name: str | None                 # set for any resource that exists, even after failure
    service_name: str | None
    type: Literal["READY", "FAILED"]
    service_endpoint: str | None = None         # READY: e.g. http://svc-ab12.atlas-c-3f2a.svc:3333
    service: ServiceConfig | None = None        # (added) configuration actually applied
    reason: str | None = None                   # FAILED
    issues: list[str] = []
```

## 9. Execution (`contracts/execution.py`), owner Lareina (Jiayu)

```python
class ExecutionStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"

class ExecutionHandle(BaseModel):
    run_id: str
    experiment_id: str

class KubernetesJobReference(BaseModel):
    namespace: str
    job_name: str                               # derived from run_id (idempotent)

class RawExecutionResults(BaseModel):           # (added) undefined in the team doc
    k6_summary: Artifact                        # summary.json
    k6_log: Artifact
    script: Artifact
    exit_code: int | None
    aborted_by: Literal["THRESHOLD", "TIMEOUT", "USER_STOP", "KILL_SWITCH"] | None = None
    retryable: bool = False

class ExecutionRecord(BaseModel):
    run_id: str
    plan: AuthorizedPlan
    status: ExecutionStatus
    job_reference: KubernetesJobReference | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result: RawExecutionResults | None
    target_endpoint: str                        # (added) from the READY ProvisioningWorkerResult
    deployment_id: str                          # (added)

class CancellationReceipt(BaseModel):           # (added)
    run_id: str
    status: ExecutionStatus
    cancelled_at: datetime
```

## 10. Result processing (`contracts/processing.py`), owner Yuanke

```python
class ResultProcessingInput(BaseModel):
    execution_result: ExecutionRecord           # RawExecutionResults inside, as artifact links
    experiment_spec: ExperimentSpec
    campaign_spec: CampaignSpec
    experiment_id: str
    campaign_id: str                            # (added)
# Output: ExperimentEvidence (section 5), persisted by the Result Processor.
```

## 11. Analysis (`contracts/analysis.py`), owner Yuanke

```python
class AnalysisContext(BaseModel):
    campaign_id: str
    campaign_spec: CampaignSpec
    latest_evidence: ExperimentEvidence | None
    # Previous experiments are retrieved with the read-only query_experiment_evidence tool.

class AnalysisResult(BaseModel):
    feedback: ExperimentFeedback
    referenced_experiment_ids: list[str]        # the Coordinator rejects unknown ids
    uncertainties: list[str]
```

The Coordinator stores `feedback` on the experiment and passes it to the next planning round through `Campaign.campaign_history`. The Analysis Agent never decides SLO pass or fail; the Result Processor does that.

## 12. Stop evaluation and report (`contracts/report.py`), owner Saumya

```python
class CampaignPhase(StrEnum):                   # see coordinator.md
    UNDERSTANDING = "UNDERSTANDING"; NEEDS_INPUT = "NEEDS_INPUT"; VALIDATING = "VALIDATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PREPARING = "PREPARING"                     # both branches in progress (RoundState)
    EXECUTING = "EXECUTING"; CLEANING_UP = "CLEANING_UP"; PROCESSING = "PROCESSING"
    ANALYZING = "ANALYZING"; EVALUATING = "EVALUATING"; REPORTING = "REPORTING"; DONE = "DONE"

class StopReason(StrEnum):
    OBJECTIVE_REACHED = "OBJECTIVE_REACHED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    NO_FEASIBLE_EXPERIMENT = "NO_FEASIBLE_EXPERIMENT"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
    CANCELLED = "CANCELLED"
    FAILURE = "FAILURE"
    REQUEST_REJECTED = "REQUEST_REJECTED"

class CapacityEstimate(BaseModel):              # deterministic, from VALID evidence
    lower_rps: float | None                     # highest offered rate where every SLO passed
    upper_rps: float | None                     # lowest offered rate where an SLO failed
    point_rps: float | None
    relative_width: float | None
    limiting_slo: SLO | None
    experiment_ids: list[str]

class Estimate(BaseModel):
    capacity: CapacityEstimate | None = None
    characterization: dict[float, list[Metric]] = {}   # workload level -> metrics

class StopDecision(BaseModel):
    iteration: int
    decision: Literal["CONTINUE", "STOP"]
    reason: StopReason | None = None
    estimate: Estimate
    explanation: str

class FinalReport(BaseModel):
    campaign_id: str
    status: Literal["FINISHED", "FAILED", "CANCELLED"]
    stop_reason: StopReason
    objective: CampaignObjective
    estimate: Estimate
    uncertainty: list[str]                      # interval width, invalid runs, untested ranges
    limits: list[str]                           # constraints that bounded the result
    findings: list[str]
    hypotheses: list[str]                       # all unverified
    experiments: list[Experiment]               # valid and invalid, with evidence and feedback
    budget_used: Budget
    defaults_applied: list[str]
    generated_at: datetime
```

Events (`contracts/events.py`): `CampaignEvent(seq, campaign_id, ts, type, level, message, data)`, with types such as `request.incomplete`, `validation.accepted`, `approval.granted`, `round.started`, `planning.proposed`, `planning.critique`, `policy.approved`, `policy.deferred`, `provisioning.proposed`, `manifests.approved`, `deployment.ready`, `round.joined`, `run.submitted`, `run.finished`, `cleanup.done`, `evidence.recorded`, `analysis.completed`, `stop.continue`, `stop.stop`, `report.generated` and `campaign.cancelled`. `AgentCallRecord` records the model, tokens, latency and status of each model call.

## 13. Component interfaces

Each interface is implemented by the owner inside its service (`agents-service` or `harness-service`) and exposed through an internal HTTP route. In `coordinator-service`, a typed HTTP client implements the same interface, so the workflow code calls `await planning.plan(context)` whether the planner is a stub, a local test double or the remote service.

```python
class RequestUnderstandingAgent(Protocol):
    async def understand(self, request: CampaignRequest) -> RequestUnderstandingResult: ...

class RequestValidator(Protocol):
    def validate(self, spec: CampaignSpec, policy: PlatformPolicy, owner_id: str) -> CampaignValidationResult: ...

class ExperimentPlanningAgent(Protocol):
    async def plan(self, context: PlanningContext) -> PlanningResult: ...

class PolicyValidator(Protocol):                # persists the decision and reservation
    def decide(self, input: PolicyCheckInput) -> PolicyDecision: ...
    def release(self, reservation_id: str) -> None: ...

class ProvisioningAgent(Protocol):
    async def provision(self, context: ProvisioningContext) -> ProvisioningResult: ...

class DeploymentValidator(Protocol):            # manifest validation; deterministic; owner TBD (open issue 3)
    def validate(self, proposal: ProvisioningResult, context: ProvisioningContext,
                 policy: PlatformPolicy, availability: ResourceAvailability) -> DeploymentValidationResult: ...
    def release(self, reservation_id: str) -> None: ...

class ProvisioningWorker(Protocol):             # persists deployment records
    async def deploy(self, approved: AuthorizedProvisioning) -> ProvisioningWorkerResult: ...
    async def cleanup(self, result: ProvisioningWorkerResult) -> None: ...   # idempotent
    async def cleanup_orphans(self, active_run_ids: set[str]) -> int: ...

class ExperimentExecutor(Protocol):             # persists execution records
    async def submit(self, plan: AuthorizedPlan, target_endpoint: str, idempotency_key: str) -> ExecutionHandle: ...
    async def get_status(self, run_id: str) -> ExecutionStatus: ...
    async def cancel(self, run_id: str, reason: str) -> CancellationReceipt: ...
    async def get_result(self, run_id: str) -> ExecutionRecord: ...

class ResultProcessor(Protocol):                # persists evidence
    async def process(self, input: ResultProcessingInput) -> ExperimentEvidence: ...

class ResultAnalysisAgent(Protocol):
    async def analyze(self, context: AnalysisContext) -> AnalysisResult: ...

def evaluate_stop(campaign: Campaign, estimate: Estimate, last: PlanningResult | None,
                  counters: "FailureCounters") -> StopDecision: ...      # Coordinator (Saumya)
def estimate(campaign_spec: CampaignSpec, evidence: list[ExperimentEvidence]) -> Estimate: ...   # tools (Yuanke)
```

The executor's `submit` gains `target_endpoint`, because the team signature had no way to pass the deployed endpoint ([open issue 6](open-issues.md#6-executor-needs-the-target-endpoint)). Each stub returns a fixed, valid output so the whole flow runs before any real component exists.

## 14. Changing a contract

Open a PR that changes `shared/contracts/atlas_contracts/` and this document together. Because every service depends on the library, the PR must keep all four services building. CODEOWNERS adds the owners of every producer and consumer. Adding an optional field needs one approval; a breaking change needs every affected owner and updated stubs and fixtures. Stored contracts also need a migration, or confirmation that the JSONB column accepts both shapes.
