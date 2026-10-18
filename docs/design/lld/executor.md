# Harness Experiment Executor

## Implemented local lifecycle

`src/harness-service/atlas_harness/executor/executor.py` now provides
`ExperimentExecutor`: async submit/cancel/wait/close and synchronous
get_status/get_record/get_result. It uses the implemented `ExecutionInput`,
`ExecutionHandle`, `ExecutionRecord` and `RawExecutionResults` contracts. Callers
must supply a read-only async verifier for existing policy authorization and
the READY deployment, checked both at submission and before launch. The original
AuthorizedPlan sketch below is still pending policy-owner agreement; no local
boolean approval replaces it.

The local registry is atomic JSON with an exclusive host-owner lock. Identical
campaign-scoped idempotency keys and payloads reuse a handle; conflicts fail.
Startup cleans up interrupted generator work and records failure without replay.
Cancellation preserves partial runtime artifacts; shutdown waits for cleanup.
Registry/API authentication, distributed reservations and independent supervision
are separate integration concerns. Details and current limitations are in the
[Executor README](../../../src/harness-service/atlas_harness/executor/README.md).

## V1 implementation boundary

Status: draft. The Kubernetes/PostgreSQL/GCS interfaces below are the original
target design, not implemented local dependencies. The current local provisioning
backend uses Docker Compose; see [local provisioning](provisioning.md).

The executor consumes `ExperimentSpec` from
`shared/contracts/atlas_contracts/experiment.py`, bound to the approved campaign,
authorization and READY deployment by the Coordinator. It reads method, path,
headers and body from that approved campaign. A bare experiment proposal is not
an authorization. The authorization payload remains to be agreed with its owner.

V1 execution will use a k6 container on `atlas-local`, targeting the worker's
`service_endpoint`, not the host-only `host_endpoint`. Submission must receive
and verify the deployment identity and endpoint in addition to the authorized
plan and idempotency key; the original signature below is incomplete.

One iteration sends one HTTP request, sequentially within a VU, without batches.
Warm-up uses the same offered rate as measurement and must be excluded from
measurement metrics. Both phases consume runtime budget. Achieved RPS and dropped
iterations must be recorded rather than assuming the requested load was achieved.
VU settings do not by themselves define every aspect of HTTP concurrency;
request/redirect behavior and concurrency enforcement require policy agreement.

The local Executor now implements idempotent submission, status, cancellation,
durable records and generator cleanup over the bounded k6 runtime. The
Coordinator requests target cleanup through the provisioning
worker. Summary metrics, raw metrics and stdout/stderr formats must be agreed with
the Result Processor before integration. Execution status, measurement quality and
SLO outcome are separate; only execution status belongs to the executor.

## Workflow

```
PlanningContext
    ↓
Planning Agent
    ↓
PlanningResult
    ├── STOP | FAILED → Coordinator
    └── PROPOSE
          ↓
       Policy Validator
          ├── Rejected → Coordinator
          └── AuthorizedPlan
                ↓
             ExperimentExecutor
                ↓
             RawExperimentResults
                ↓
             ResultProcessor
                ↓
             ExperimentEvidence
```

## Data Schema

```
AuthorizedPlan:
    experiment_id: str
	experiment_id: str
    experiment_spec: ExperimentSpec
    authorization: ExecutionAuthorization

ExecutionHandle:
	run_id: str
	experiment_id: str

ExecutionRecord:
    run_id: str
    plan: AuthorizedPlan
    status: ExecutionStatus
    job_reference: KubernetesJobReference | None
    created_at: datetime
    started_at: datetime | None         
    finished_at: datetime | None         
    result: RawExecutionResults | None
```

## Core Methods

```
ExperimentExecutor:
	clients:
		kubernetes_client
		postgresql_client
		gcs_client
	
	public:
		
		submit(plan: AuthorizedPlan, idempotency_key: str) -> ExecutionHandle
		get_status(run_id: str) -> ExecutionStatus
		cancel(run_id: str, reason: str) -> CancellationReceipt
		get_result(run_id: str) -> RawExecutionResults
```
