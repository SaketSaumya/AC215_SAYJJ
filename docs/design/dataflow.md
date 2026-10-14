# Data Flow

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

## 2. Containers, components and stores (level 1)

Grouped by the four application containers ([D1](decisions.md#d1-four-application-containers)). Every arrow between containers is an HTTP call made by the coordinator's clients. Numbers are the workflow steps; 5 to 6 (branch A) and 7 to 8 (branch B) run in parallel.

```mermaid
flowchart TB
    subgraph FE["frontend"]
        UI["Reflex dashboard"]
    end
    subgraph CS["coordinator-service"]
        API["Public API"]
        CO["Workflow runtime<br/>campaign + round state"]
    end
    subgraph AS["agents-service"]
        RU["2 Request Understanding"]
        PL["5 Experiment Planning"]
        PA["7 Provisioning Agent"]
        AN["12 Result Analysis"]
        TL["read-only tools"]
    end
    subgraph HS["harness-service"]
        RV["3 Request Validator"]
        PV["6 Policy Validator"]
        MV["7b Manifest validation<br/>(owner TBD)"]
        PW["8 Provisioning Worker"]
        EX["10 Executor"]
        RP["11 Result Processor"]
    end
    PG[("PostgreSQL")]
    GCS[("GCS")]
    K8S["Kubernetes namespace<br/>target + k6 Job"]
    VX["Vertex AI / Gemini"]
    CH[("ChromaDB<br/>optional")]
    PM[("Prometheus<br/>optional")]

    UI -- "public REST" --> API
    API -- "intent, stop flag" --> PG
    PG -- "claim" --> CO
    CO -- "contracts over HTTP" --> AS
    CO -- "contracts over HTTP" --> HS
    CO -- "campaign state, agent outputs,<br/>feedback, stop decisions, report" --> PG
    AS --> VX
    TL -- "read-only role, campaign views" --> PG
    TL -.-> CH
    PV & MV & PW & EX & RP -- "operation state" --> PG
    PW & EX -- "Kubernetes API" --> K8S
    MV & EX & RP --> GCS
    RP -.-> PM
    K8S -.-> PM
    PG -- "status, events, report" --> API
```

The Supervisor (placement open, [issue 29](open-issues.md#29-four-container-runtime-integration-2026-10-13)) reads stop flags and deadlines from PostgreSQL and cancels or cleans up through the harness.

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
