# Provisioning, Execution and Result Processing

How the harness runs the service under test and the load generator, and how raw output becomes evidence: steps 6 and 7 of the [workflow](workflow.md), plus provisioning. The Harness **owns the experiment execution state** and persists its own transitions (deployments, executions, evidence). In MS2 this all runs on local Docker; MS3 adds a GKE backend behind the same interfaces ([D8](decisions.md#d8-local-docker-in-ms2-gke-from-ms3)).

Owners: Provisioning Worker, Akul; Experiment Executor, Jiayu; Result Processor, Yuanke.

## 1. Sandbox layout (local Docker, MS2)

```mermaid
flowchart LR
    subgraph platform["compose network: atlas"]
        CO["coordinator / supervisor<br/>(Docker socket mounted)"]
        PM[("prometheus<br/>optional")]
        CA["cadvisor<br/>optional"]
    end
    subgraph sandbox["internal network: atlas-c-3f2a9c (no internet)"]
        SUT["atlas-sut-3f2a9c<br/>--cpus 1.0 --memory 512m"]
        K6["atlas-k6-&lt;execution_id&gt;<br/>--cpus 1.0 --memory 512m"]
        PR["atlas-probe (curl)<br/>readiness checks"]
    end
    CO -- "Docker API" --> sandbox
    K6 -- "HTTP load" --> SUT
    PR -- "GET health_path" --> SUT
    CA -- "reads all containers" --> PM
```

| Item | Rule |
|---|---|
| Network | One `--internal` Docker network per campaign, named `atlas-c-<first 6 hex of campaign_id>`. Containers on it cannot reach the internet or other campaigns |
| Target container | `atlas-sut-<short id>`, with resource limits from the approved spec, no published ports, `--restart=no` |
| k6 container | `atlas-k6-<execution_id>`: one job per execution, limited to `generator_resources`, removed after its artifacts are collected. Submitting the same `execution_id` twice finds the existing container instead of starting another |
| Labels on every container and network | `atlas.campaign_id`, `atlas.role` (`sut`, `k6`, `probe`), `atlas.execution_id` and `atlas.experiment_id` (k6 only), `atlas.owner_id`. The Supervisor finds orphans by these labels |
| Readiness | A short-lived probe container on the campaign network calls `GET http://atlas-sut-…:<port><health_path>` every 2 s until it returns 2xx or `readiness_timeout_s` passes (owner may choose another method in the LLD) |
| Reset | `docker restart` of the target, then readiness again (when `ExperimentProposal.reset_target` is true) |
| Teardown | Remove the k6 containers, the target and the network. Safe to repeat |
| Docker access | Only `coordinator` and `supervisor` mount `/var/run/docker.sock` (development only; GKE uses a scoped Kubernetes service account) |

### GKE layout (MS3)

| Local Docker | GKE |
|---|---|
| Campaign network | Namespace `atlas-c-<id>` with a `ResourceQuota` and a `NetworkPolicy` (only k6 may reach the target; no egress) |
| Target container | `Deployment` (1 replica) and a `ClusterIP Service` |
| k6 container | `Job` named after `execution_id`, with `activeDeadlineSeconds = hard_timeout_s` and `backoffLimit: 0` |
| Probe container | Readiness probe on the Deployment |
| cAdvisor (optional) | Kubelet cAdvisor metrics scraped by Prometheus |
| Teardown | Delete the namespace |

## 2. Executor responsibilities

| Responsibility | Rule |
|---|---|
| Independent target authorization | Before every submission, check that `target_url` belongs to the campaign's own `READY` deployment and that the image is still allowed by the current platform policy. Otherwise refuse with `FAILED` (not retryable) |
| Idempotent job | Job and container names derive from `execution_id`; `submit` on an existing `execution_id` returns its current record |
| Monitoring | `monitor(execution_id)` reads the container or Job status, updates the `executions` row, and collects artifacts once the job ends |
| Status mapping | k6 exit 0 → `SUCCEEDED`; thresholds aborted the run (k6 exit 99) → `SUCCEEDED` with `aborted_by = "threshold"` (the processor marks it invalid); other non-zero exit, image pull or container errors → `FAILED` (`retryable = true` for infrastructure errors); past the deadline → `TIMED_OUT` (retryable); stopped → `CANCELLED` |
| Persistence | The executor writes every transition of its `executions` row; the Coordinator only reads it |

## 3. Load generation with k6

The executor writes one k6 script per execution from a template (`harness/executor/k6/template.js.j2`), using `AuthorizedExperiment.load` and `workload`. Rules:

1. **Open-loop only**: `constant-arrival-rate` or `ramping-arrival-rate`, so the offered rate does not slow down when the target slows down.
2. **Two scenarios**: `warmup` (`warmup_s`), then `measure` (`duration_s`, `startTime = warmup_s`). Evidence uses only `measure` metrics.
3. **Endpoint mix**: each iteration picks an endpoint by weight, sends it with `request_timeout_ms`, and tags the request with `endpoint`.
4. **Per-scenario metrics in the summary**: k6 reports sub-metrics only for metrics with thresholds. The template therefore defines no-op thresholds on `http_req_duration{scenario:measure}`, `http_req_failed{scenario:measure}` and `http_reqs{scenario:measure}`, and sets `summaryTrendStats` to `avg, p(50), p(95), p(99), max`.
5. **Safety abort**: `http_req_failed: [{threshold: "rate<0.5", abortOnFail: true, delayAbortEval: "10s"}]`. This emergency stop is recorded as `aborted_by = "threshold"` and is different from failing the SLO.
6. **Hard limits**: `maxVUs = min(load.max_vus, policy limit)`. The container is killed at `hard_timeout_s` even if k6 does not exit.
7. **Error types**: custom counters for 4xx, 429, 5xx, timeouts and connection errors.
8. **Output**: `handleSummary` writes `summary.json` to a mounted folder; stdout and stderr become `k6.log`.

The planner's `LoadProfile` maps directly onto these k6 options:

| `LoadProfile` | k6 |
|---|---|
| `executor` | scenario `executor` |
| `rate_rps` | `rate` with `timeUnit: "1s"` |
| `stages` | `stages: [{duration: "<n>s", target: <rps>}]` |
| `pre_allocated_vus`, `max_vus` | `preAllocatedVUs`, `maxVUs` |
| `duration_s`, `warmup_s` | `measure.duration`, `warmup.duration`, `measure.startTime` |

## 4. Artifacts

All raw files go through `atlas/storage/` (local folder in development, GCS in the cloud), at:

```
campaigns/<campaign_id>/executions/<execution_id>/
    script.js            # exact k6 script that ran
    summary.json         # k6 end-of-test summary
    k6.log               # stdout and stderr
    resources.json       # Prometheus series used for the evidence (when Prometheus is enabled)
```

## 5. Result processing

The Result Processor turns an `ExecutionResult` and its artifacts into `ExperimentEvidence` and persists it. It keeps three outcomes separate, as the workflow requires: execution success ≠ valid measurement ≠ SLO pass.

1. **Execution status.** Copy it from the `ExecutionResult`. If it is not `SUCCEEDED`, the evidence is `INVALID` with reason `execution_<status>` and `slo_result = not_evaluated`.
2. **Request metrics from k6** (always available). Read `summary.json` and take the `{scenario:measure}` sub-metrics: request count and rate, latency percentiles, failure rate, `dropped_iterations` and the error counters.
3. **Target resource metrics from Prometheus** (optional, when `PROMETHEUS_URL` is set). Query over the measurement window (`started_at + warmup_s` to `finished_at`):
   - Target CPU: `rate(container_cpu_usage_seconds_total{name="atlas-sut-<id>"}[15s])` (average and maximum)
   - Target memory: `max_over_time(container_memory_working_set_bytes{name="atlas-sut-<id>"}[…])`
   - Generator CPU: the same CPU query for `atlas-k6-<execution_id>`, used to detect a load-generator bottleneck

   Without Prometheus, the resource fields are empty and generator saturation is judged from k6 alone (dropped iterations and achieved rate).
4. **Measurement validity.**

| Condition | Validity | Reason | Retryable |
|---|---|---|---|
| Execution not `SUCCEEDED`, or no measured requests | `invalid` | `execution_<status>`, `no_samples` | per `ExecutionResult.retryable` |
| Aborted by the safety threshold | `invalid` | `emergency_abort` | no (replan) |
| `dropped_iterations > 1 %` of planned iterations, or generator CPU above 90 % of its limit | `invalid` | `generator_limited` | no (replan) |
| Fewer than 100 measured requests | `invalid` | `too_few_samples` | yes |
| Otherwise | `valid` | | |

A target that cannot keep up (achieved rate below offered while the generator is healthy) is a **valid** measurement of saturation, not a generator problem. These thresholds are starting values for Yuanke's LLD.

5. **SLO result.** Evaluated only for valid measurements: `pass` when every configured latency bound and the error-rate bound hold, otherwise `fail`. It is `not_evaluated` for invalid measurements or objectives without an SLO.
6. **Persist.** Write `resources.json` to the artifact store and the `evidence` row (idempotent on `execution_id`), then return the evidence to the Coordinator.
