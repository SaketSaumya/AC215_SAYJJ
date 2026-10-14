# Data Flow

> **Runtime-layout update (2026-10-13):** The team now uses four application containers. See [code-structure.md](code-structure.md) for the actual starter folders and service boundaries. Older `src/api-service` paths, in-process calls and startup commands below are draft material awaiting migration; this scaffold is not runnable yet.

How data enters ATLAS, moves between components and where it is stored, following the [workflow](workflow.md). Contracts are in [contracts.md](contracts.md), tables in [database.md](database.md). The evidence store is PostgreSQL (state, records, decisions, summaries) plus GCS (manifest bundles, raw k6 output, logs, reports).

## 1. Context (level 0)

```mermaid
flowchart LR
    U(["User"]) -- "intent, JSON spec, answers,<br/>approval, stop" --> A["ATLAS"]
    A -- "questions, plan, live status,<br/>final report" --> U
    AD(["Admin"]) -- "approved targets, policy,<br/>kill switch" --> A
    A -- "prompts, tool results" --> G["Vertex AI<br/>Gemini + embeddings"]
    G -- "structured outputs" --> A
    A -- "manifests, k6 Jobs" --> K["Kubernetes<br/>kind / GKE"]
    K -- "status, k6 output, metrics" --> A
    R["Container registry"] -- "image metadata" --> A
    D[("Docs, API specs,<br/>runbooks")] -- "ingestion" --> A
```

## 2. Components and stores (level 1)

Numbers are the workflow steps; 5 to 6 (branch A) and 7 to 8 (branch B) run in parallel.

```mermaid
flowchart TB
    UI["Frontend"] --> API["API"]
    API --> PG[("PostgreSQL")]
    PG -- "claim" --> CO["Coordinator<br/>campaign state, round state"]

    CO <-- "2 CampaignRequest / RequestUnderstandingResult" --> RU["Request Understanding Agent"]
    CO <-- "3 CampaignSpec / CampaignValidationResult" --> RV["Request Validator"]
    CO <-- "5 PlanningContext / PlanningResult" --> PL["Planning Agent"]
    CO <-- "6 PolicyCheckInput / PolicyDecision" --> PV["Policy Validator"]
    CO <-- "7 ProvisioningContext / ProvisioningResult" --> PA["Provisioning Agent"]
    CO <-- "7b proposal / DeploymentValidationResult" --> MV["Manifest validation<br/>(owner TBD)"]
    CO <-- "8, cleanup AuthorizedProvisioning / ProvisioningWorkerResult" --> PW["Provisioning Worker"]
    CO <-- "10 AuthorizedPlan + endpoint / ExecutionRecord" --> EX["Executor"]
    CO <-- "11 ResultProcessingInput / ExperimentEvidence" --> RP["Result Processor"]
    CO <-- "12 AnalysisContext / AnalysisResult" --> AN["Result Analysis Agent"]

    RU & PL & PA & AN -- "read-only tools" --> TL["Tool layer"]
    TL --> CH[("ChromaDB")]
    TL -- "campaign-scoped views" --> PG
    TL -- "image metadata" --> REG["Registry"]

    PV -- "decisions, reservations, runs" --> PG
    MV -- "bundle" --> GCS[("GCS")]
    MV -- "service reservation" --> PG
    MV & PW -- "deployments" --> PG
    PW -- "apply / delete" --> K8S["Kubernetes namespace"]
    EX -- "k6 Job" --> K8S
    EX -- "runs" --> PG
    EX -- "script, summary, log" --> GCS
    RP -- "evidence" --> PG
    RP -.-> PM[("Prometheus<br/>optional")]
    K8S -.-> PM
    CO -- "rounds, experiments, feedback, stop decisions, report" --> PG
    SV["Supervisor"] -- "cancel, cleanup" --> K8S
    SV <--> PG
    PG --> API --> UI
```

## 3. One round

```mermaid
sequenceDiagram
    autonumber
    participant CO as Coordinator
    participant PL as Planning Agent
    participant PV as Policy Validator
    participant PA as Provisioning Agent
    participant MV as Manifest validation
    participant PW as Provisioning Worker
    participant EX as Executor
    participant RP as Result Processor
    participant AN as Analysis Agent
    participant DB as PostgreSQL

    CO->>DB: round n started (both branches)
    par Branch A: experiment
        CO->>PL: PlanningContext (campaign, history, feedback, current_service)
        PL->>PL: planner, critic, reviser (at most 2 revisions)
        PL-->>CO: PROPOSE (ExperimentSpec)
        CO->>PV: PolicyCheckInput
        PV->>DB: decision, reservation, run row
        PV-->>CO: APPROVED + AuthorizedPlan
    and Branch B: service under test
        CO->>PA: ProvisioningContext (current_service)
        PA-->>CO: PROPOSE (Deployment + Service YAML)
        CO->>MV: proposal + context
        MV->>DB: service reservation, bundle
        MV-->>CO: AuthorizedProvisioning
        CO->>PW: deploy
        PW->>DB: deployment READY
        PW-->>CO: READY + service_endpoint
    end
    CO->>DB: round joined (wait for both)
    CO->>EX: submit(AuthorizedPlan, endpoint, run_id)
    loop every 5 s
        CO->>EX: get_status(run_id)
    end
    CO->>EX: get_result(run_id)
    CO->>PW: cleanup
    CO->>RP: ResultProcessingInput
    RP->>DB: ExperimentEvidence
    RP-->>CO: evidence (quality, SLO results)
    CO->>AN: AnalysisContext (latest evidence)
    AN->>DB: read past experiments (read-only)
    AN-->>CO: AnalysisResult (feedback)
    CO->>DB: feedback, StopDecision (CONTINUE: round n+1)
```

## 4. Lineage

| Contract | Produced by | Persisted by | Stored in |
|---|---|---|---|
| `CampaignRequest`, answers | API | API | `campaigns`, `campaign_messages` |
| `RequestDraft` | Request Understanding Agent | Coordinator | `request_drafts` |
| `RequestUnderstandingResult`, `CampaignSpec` | Request Understanding Agent | Coordinator | `campaign_specs.spec`, `campaign_messages` |
| `CampaignValidationResult` | Request Validator | Coordinator | `campaign_specs.validation`; `campaigns.current_service` |
| `RoundState` | Coordinator | Coordinator | `rounds` |
| `PlanningResult`, `Critique`s | Planning Agent | Coordinator | `planning_results`, `experiments.spec` |
| `PolicyDecision`, `AuthorizedPlan` | Policy Validator | Policy Validator | `policy_decisions`, `budget_reservations`, `runs.authorized_plan` |
| `ProvisioningResult` | Provisioning Agent | Coordinator | `deployments.proposal` |
| `DeploymentValidationResult`, `AuthorizedProvisioning` | Manifest validation | Manifest validation | `deployments.validation`, `budget_reservations`; bundle in GCS |
| `ProvisioningWorkerResult` | Provisioning Worker | Provisioning Worker | `deployments` |
| `ExecutionRecord`, `RawExecutionResults` | Executor | Executor | `runs`; raw files in GCS |
| `ExperimentEvidence` | Result Processor | Result Processor | `evidence`; `resources.json` in GCS |
| `AnalysisResult`, `ExperimentFeedback` | Result Analysis Agent | Coordinator | `experiments.analysis`, `experiments.feedback` |
| `StopDecision`, `Estimate` | Coordinator | Coordinator | `stop_decisions` |
| `FinalReport` | Coordinator | Coordinator | `campaign_reports`; copy in GCS |

## 5. Where data lives

| Store | Contents | Written by | Read by |
|---|---|---|---|
| PostgreSQL | Users, sessions, targets, campaign state, records, decisions, reservations, evidence, feedback, reports, events | API, Coordinator, Harness, Supervisor, ingest | API, Coordinator, Harness, agent tools (read-only views) |
| GCS (local folder in development) | Manifest bundles, k6 scripts, summaries and logs, resource series, reports | Manifest validation, Executor, Result Processor, Coordinator | Provisioning Worker, Result Processor, API (downloads) |
| Prometheus (optional) | Pod CPU and memory of the target and the k6 Job | Prometheus scraping | Result Processor |
| ChromaDB | Embedded document chunks | ingest | `retrieve_knowledge` |
| Kubernetes | Live Deployments, Services and Jobs (short-lived) | Provisioning Worker, Executor | Supervisor (orphans) |
