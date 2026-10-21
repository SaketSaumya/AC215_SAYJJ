# ATLAS Data

> Historical data-design proposal: the GKE/GCS/ChromaDB paths below are planned, not the local MS2 implementation. For current PostgreSQL/MongoDB/local-artifact storage and versioning, use the [MS2 data inventory](milestone2-data-management.md).

ATLAS does not rely on a fixed, pre-existing dataset. Its primary data is generated incrementally as experiments run on user-provided or sample services. This covers two of the course's minimum-complexity components: **heterogeneous data** (time series, logs, configurations and documentation aligned per experiment) and **scalability** (parallel, isolated experiments for many users on GKE).

See [architecture.md](architecture.md) for the components that produce and consume this data.

## 1. Data sources

| Source | What it contains | How it is used | Quality issues and mitigation |
|---|---|---|---|
| **Generated experiment data** | Measurements from controlled load tests: workload, latency, errors, resource usage, logs and experiment configurations | Builds an accumulating experiment history for capacity estimation, experiment comparison and agent-assisted analysis | Noise from transient conditions and resource contention. Mitigated with isolated environments, repeated measurements when needed, and validity checks |
| **Service and documentation context** | User-provided service information, experiment requirements, and public or uploaded documentation, API specifications and runbooks | Defines experiments and gives the agents context to plan tests and interpret results | Inputs may be incomplete, inconsistent or outdated. Mitigated by validating structured inputs and grounding agent reasoning in retrieved documentation and measured results |
| **Sample targets** | QuickPizza (Grafana's public demo application, Apache-2.0, built for k6 load-testing workshops, with monolithic and microservice deployment modes) and small team-built sample services | Development, demonstrations and evaluation against known behavior | Sample services must be representative; known characteristics provide ground truth |

## 2. Where each piece of data lives

```mermaid
flowchart LR
    U["User request<br/>NL + JSON spec"] --> PG[("PostgreSQL")]
    D["Docs, API specs,<br/>runbooks"] --> VS[("ChromaDB<br/>RAG")]
    EX["Experiment Executor<br/>k6 Jobs on kind / GKE"] --> RAW[("GCS<br/>raw metrics, logs, artifacts")]
    SUT["Service under test"] -.-> PR[("Prometheus (optional)<br/>time series")]
    RAW --> RP["Result Processor"]
    PR --> RP
    RP --> PG
    PG --> A["Agents via<br/>shared tool layer"]
    VS --> A
    PG --> UI["Dashboard"]
```

| Store | Contents |
|---|---|
| PostgreSQL | Evidence store for state, summaries and decisions: campaign requests and specifications, campaign state and plan, experiment proposals, policy decisions, budget reservations, execution records, evidence, analyses, stop evaluations, final reports, audit trail |
| Prometheus (optional) | Time-series resource metrics of the service under test and the load generator |
| GCS | Raw metrics, logs and artifacts: k6 scripts and summaries, execution logs |
| ChromaDB (optional) | RAG store: embedded chunks (Vertex AI embeddings) of documentation, API specifications and runbooks for knowledge retrieval |

## 3. Experiment evidence

The full `ExperimentEvidence` contract is in [design/contracts.md](design/contracts.md#5-experiment-contractsexperimentpy). The quality rules are in [design/execution.md](design/execution.md#4-result-processing-step-11-yuanke). The main fields:

| Field | Meaning |
|---|---|
| `experiment_id`, `run_id` | Identifiers. A run is one attempt with its own deployment and k6 Job; findings cite experiment IDs |
| `experiment_spec` | Service configuration (CPU, memory, replicas) and load profile that produced the evidence |
| `started_time`, `ended_time` | Measurement window, warm-up excluded |
| `execution_status` | Whether the k6 Job ran to completion (`SUCCEEDED`, `FAILED`, `TIMED_OUT`, `CANCELLED`) |
| `quality` | `VALID`, `PARTIAL` or `INVALID`, with issues such as `generator_limited` or `too_few_samples`. Separate from execution status |
| `slo_results` | `PASS`, `FAIL` or `NOT_EVALUATED` per SLO. Separate from quality: a valid measurement can fail an SLO |
| `metrics` | Latency percentiles, throughput, error rate; plus `offered_rps` and `achieved_rps` |
| `resource_usage` | CPU and memory of the service and the load generator (optional, from Prometheus) |
| `logs`, `artifacts` | GCS references for k6 output, logs and the manifests used |

## 4. Considered and not used

| Dataset | Why not |
|---|---|
| HPO-B (hyperparameter benchmark) | The ML workload was removed from scope |
| Alibaba microservices trace v2022 | No license file; very large; production services rarely show their capacity limits |
| Azure Functions and LLM inference traces (CC-BY 4.0) | Not required by the current design; could later supply realistic traffic shapes and LLM request sizes |
