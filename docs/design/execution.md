# Provisioning, Execution and Result Processing

> **Local milestone update (2026-10-15):** provisioning uses Docker Compose, with validation inside the existing provisioning worker. See [implemented local design](lld/provisioning.md) and [demo instructions](lld/provisioning-local-demo.md). Kubernetes-specific sections below remain the future/cloud design. The executor must use the local worker's returned endpoint for this milestone.

How the Harness deploys the service under test, runs the load test and turns raw output into evidence. These are branch B of each round (steps 7 to 8), then steps 10 and 11 of the [workflow](workflow.md). Branch B runs **in parallel** with planning and policy approval, using the campaign's current service configuration. Harness components own their operation state and persist it: deployments, runs and evidence.

Owners:
- Provisioning Agent, manifest checks and Provisioning Worker: Akul.
- Deployment Validator: proposed Yuanke ([open issue 3](open-issues.md#3-who-validates-and-authorizes-manifests)).
- Experiment Executor: Lareina (Jiayu).
- Result Processor: Yuanke.

## 1. One runtime: Kubernetes, locally and on GKE

The team design generates Kubernetes `Deployment` and `Service` manifests and runs k6 as Kubernetes Jobs. To use the same manifests and client code everywhere, development uses a local Kubernetes cluster, [kind](https://kind.sigs.k8s.io/) ("Kubernetes in Docker"; the course covers local Kubernetes in Lecture 19). The cloud uses GKE. Only the kubeconfig differs ([D8](decisions.md#d8-docker-compose-for-the-local-milestone-kubernetes-later)).

```mermaid
flowchart LR
    subgraph platform["Platform (docker compose locally, GKE in the cloud)"]
        CO["harness-service<br/>Kubernetes client (only it holds credentials)"]
        PM[("prometheus<br/>optional")]
    end
    subgraph ns["Namespace atlas-c-&lt;campaign&gt; (ResourceQuota, NetworkPolicy)"]
        DEP["Deployment svc-&lt;deployment&gt;<br/>requests = limits = current service config"]
        SVC["Service svc-&lt;deployment&gt;<br/>ClusterIP"]
        JOB["Job k6-&lt;run&gt;<br/>activeDeadlineSeconds"]
    end
    CO -- "apply approved manifests, create Job" --> ns
    JOB -- "HTTP load" --> SVC --> DEP
    DEP -. "kubelet cAdvisor" .-> PM
```

| Item | Rule |
|---|---|
| Namespace | One per campaign, `atlas-c-<first 8 hex of campaign_id>`, created by the Coordinator with a `ResourceQuota` (the campaign's maximum service plus generator resources) and a `NetworkPolicy` (only k6 Jobs in the namespace may reach the Service; no egress except DNS) |
| Names | `svc-<deployment8>` for the Deployment and Service (from `deployment_id`), `k6-<run8>` for the Job (from `run_id`). Re-applying finds the same objects |
| Labels | `atlas.io/campaign`, `atlas.io/experiment`, `atlas.io/run`, `atlas.io/role` (`target`, `loadgen`), `atlas.io/owner`. The Supervisor finds orphans by these labels |
| Credentials | Only `harness-service` holds Kubernetes credentials (a scoped service account). The Coordinator and the Supervisor deploy, cancel and clean up through the harness API; agents never see the cluster |

## 2. Provisioning: branch B (steps 7 to 8)

### Where the configuration comes from

Branch B starts at the same time as planning, so it cannot use anything the planner decides in the same round. It deploys `campaign.current_service`:
- in round 1, the user's values plus documented defaults, set at validation;
- in later rounds, the same configuration, unless an approved `service_change` from an earlier round replaced it.

### 7. Provisioning Agent (Akul)

From the team design. The agent generates `Deployment` and `Service` YAML for the approved image, using the CPU, memory and replicas in `ProvisioningContext.service`.

```text
ProvisioningContext (campaign, namespace, iteration, deployment_id, image, service)
    ↓
validate_context: IMAGE target with a reference; deployment belongs to the campaign;
                  CPU, memory, namespace present and within the environment constraints
    ↓
resolve_container_port: explicit port → use it
                        else inspect_image_metadata: one exposed TCP port → use it
                        missing or ambiguous → INCOMPLETE
    ↓
generate Deployment + Service YAML (model call, bounded timeout)
    ↓
check_manifests (deterministic) → invalid: FAILED; valid: PROPOSE
```

`check_manifests` verifies that:
- the YAML parses and contains only one Deployment and one Service;
- the image, namespace, resources and replica count match the input;
- the selectors match the labels;
- the container port, Service target port and readiness probe agree;
- no environment variables, secrets, command overrides or volumes are introduced;
- the returned service name matches the Service.

There is no internal critic loop: invalid generation returns `FAILED`.

A port that cannot be resolved should be caught much earlier, during request understanding and initial validation (`PORT_UNKNOWN`), so `INCOMPLETE` here should not occur. If it does, the Coordinator treats it as a failed provisioning attempt rather than pausing a running campaign to ask the user ([open issue 4](open-issues.md#4-provisioning-agent-asking-questions-mid-campaign)).

### 7b. Manifest validation (owner TBD)

The diagram states that manifest validation is required before deployment and that its owner is still TBD. Proposed contract ([open issue 3](open-issues.md#3-who-validates-and-authorizes-manifests)), a deterministic step that:

1. Re-runs `check_manifests` against the **`ProvisioningContext`** built by the Coordinator, not the agent's own reading of it: the image must equal the approved image, the resources must equal `context.service`, and the namespace and names must match `deployment_id`.
2. Checks the platform policy: allowed image prefix, resources within `max_service`, no privileged settings, requests equal to limits.
3. **Reserves the service's CPU and memory** against platform availability. Branch A's Policy Validator does not see these resources ([open issue 12](open-issues.md#12-resource-admission-for-the-parallel-provisioning-branch)).
4. Stores the exact bundle in GCS with its SHA-256 and returns `AuthorizedProvisioning`. The worker accepts nothing else and applies only a matching hash.

### 8. Provisioning Worker (Akul)

From the team design.

```text
AuthorizedProvisioning
    ↓
apply Deployment and Service (server-side apply, stable names)
    ↓
wait for Deployment readiness (bounded timeout)
    ├── error / timeout → FAILED (with any resource names already created)
    └── ready → READY + service_endpoint (http://svc-<deployment8>.<namespace>.svc.cluster.local:<port>)
```

| Rule | Detail |
|---|---|
| Only authorized bundles | Rejects anything without a matching `AuthorizedProvisioning` and hash |
| No changes | Applies the manifests exactly as approved |
| Idempotent | Stable names; re-applying the same run is a no-op |
| Bounded | All Kubernetes calls and the readiness wait have timeouts |
| Partial failure | `FAILED` still lists the resources that exist, so cleanup can remove them |
| `cleanup(result)` | Deletes only that run's objects; succeeds if they are already gone; reports an error if deletion fails |
| Cleanup timing | The Coordinator requests cleanup after every experiment and after any failure. A deployment that stays `READY` without a run (branch A deferred) is cleaned up by the Supervisor after `max_idle_deployment_seconds` |

`READY` means Kubernetes reports the Pod ready (the readiness probe on `port` and `health_path` passes). It does not mean the experiment has passed. There is no separate readiness-acceptance step: the Request Validator checks schema, scope and authorization only.

## 3. Execution (step 10, Lareina)

Executor interface from the team design: `submit(plan, target_endpoint, idempotency_key)`, `get_status(run_id)`, `cancel(run_id, reason)`, `get_result(run_id)`. The executor persists its `ExecutionRecord`.

| Responsibility | Rule |
|---|---|
| Independent target authorization | Before submitting: the endpoint must be the `service_endpoint` of this round's `READY` deployment in the campaign's namespace, the authorization must not have expired, and the deployed image must still be allowed by policy |
| Idempotent job | Job name `k6-<run8>`; `submit` with an existing `idempotency_key` returns the existing handle |
| Job settings | `backoffLimit: 0`; `activeDeadlineSeconds = authorization.deadline_seconds`; resources = `authorization.generator`; the script is mounted from a ConfigMap |
| Status mapping | k6 exit 0 → `SUCCEEDED`; threshold abort (exit 99) → `SUCCEEDED` with `aborted_by = THRESHOLD`; image pull or scheduling errors → `FAILED`, retryable; other non-zero exit → `FAILED`; deadline → `TIMED_OUT`, retryable; cancel → `CANCELLED` |
| Results | After the Job ends: copy `summary.json`, the log and the script to GCS; build `RawExecutionResults` |

### k6 script rules

1. **Open-loop executors only** (`constant-arrival-rate`, `ramping-arrival-rate`), so the offered rate does not drop when the target slows down.
2. **Two scenarios:** `warmup`, then `measure` (`startTime = warmup_seconds`). Evidence uses only `measure`.
3. **Endpoint mix** by weight from `Workload`, each request tagged with its endpoint and sent with `request_timeout_ms`.
4. **Summary sub-metrics:** no-op thresholds on `{scenario:measure}` metrics make k6 report them; `summaryTrendStats` includes p50, p90, p95, p99, avg and max.
5. **Safety abort:** `http_req_failed rate<0.5` with `abortOnFail` after 10 s. This emergency stop is recorded separately from the SLO result.
6. **Error counters** for 4xx, 429, 5xx, timeouts and connection errors.

### Artifacts (GCS)

```
campaigns/<campaign_id>/runs/<run_id>/
    manifests.yaml     # approved bundle (hash in deployments.bundle_sha256)
    script.js
    summary.json
    k6.log
    resources.json     # Prometheus series, when enabled
campaigns/<campaign_id>/report.json
```

## 4. Result processing (step 11, Yuanke)

From the team design: convert k6 output into `ExperimentEvidence`, mark measurement quality, evaluate the applicable SLOs and store the evidence in PostgreSQL. Execution status, measurement quality and SLO results are separate fields.

1. **Execution status** is copied from the `ExecutionRecord`. If the run did not succeed, quality is `INVALID` and every SLO is `NOT_EVALUATED`.
2. **Metrics from k6** (always available): offered and achieved rate, latency percentiles, error rate and breakdown, dropped iterations.
3. **Resource usage from Prometheus** (optional): Pod CPU and memory for the target and the k6 Job over the measurement window. Without Prometheus, `resource_usage` is empty.
4. **Quality.**

| Condition | Quality | Issue | Retryable |
|---|---|---|---|
| Run not `SUCCEEDED`, or no measured requests | `INVALID` | `run_<status>`, `no_samples` | per `RawExecutionResults.retryable` |
| Safety abort | `INVALID` | `emergency_abort` | no (replan) |
| Generator-limited: dropped iterations above 1 %, or generator CPU above 90 % | `INVALID` | `generator_limited` | no (replan) |
| Fewer than 100 measured requests | `INVALID` | `too_few_samples` | yes |
| Minor gaps: dropped iterations between 0.1 % and 1 %, or achieved rate 90–95 % of offered while the generator is healthy | `PARTIAL` | `minor_drops` | |
| Otherwise | `VALID` | | |

A target that cannot keep up while the generator is healthy is a valid measurement of saturation, not a generator problem. These thresholds are starting values for Yuanke's LLD.

5. **SLO results.** Each SLO is `PASS` or `FAIL` for `VALID` and `PARTIAL` evidence, and `NOT_EVALUATED` for `INVALID`.
6. **Persist** the evidence (keyed by `run_id`) and return it to the Coordinator.
