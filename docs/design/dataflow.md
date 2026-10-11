# Data Flow

How data enters ATLAS, moves between components and where it is stored, following the decided [workflow](workflow.md). Contracts are defined in [contracts.md](contracts.md) and tables in [database.md](database.md). The **evidence store** is PostgreSQL (state, summaries, decisions) plus GCS (raw metrics, logs, artifacts).

## 1. Context (level 0)

```mermaid
flowchart LR
    U(["User"]) -- "intent, JSON spec,<br/>answers, approval, stop" --> A["ATLAS"]
    A -- "questions, plan,<br/>live status, report" --> U
    AD(["Admin"]) -- "targets, policy,<br/>kill switch" --> A
    A -- "prompts, tool results" --> G["Vertex AI<br/>Gemini + embeddings"]
    G -- "structured outputs,<br/>embeddings" --> A
    A -- "deploy, HTTP load" --> S["Service under test<br/>(sandbox)"]
    S -- "responses, resource metrics" --> A
    D[("Docs, API specs,<br/>runbooks")] -- "ingestion" --> A
```

## 2. Components and stores (level 1)

Numbers are the workflow steps.

```mermaid
flowchart TB
    UI["Frontend"] -- "1 request, answers,<br/>approval, stop" --> API["API"]
    API --> PG[("PostgreSQL<br/>state, summaries, decisions")]
    PG -- "claim" --> CO["Coordinator<br/>owns campaign state"]

    CO <-- "2 CampaignRequest / RequestUnderstandingResult" --> RU["Request Understanding"]
    CO <-- "3 CampaignSpec / CampaignValidationResult" --> RV["Request Validator"]
    CO <-- "ProvisioningSpec / Deployment" --> PW["Provisioning Worker"]
    CO <-- "4 PlanningContext / PlanningResult" --> PL["Planning"]
    CO <-- "5 ExperimentProposal / PolicyDecision" --> PV["Policy Validator"]
    CO <-- "6 AuthorizedExperiment / ExecutionResult" --> EX["Executor"]
    CO <-- "7 ExecutionResult / ExperimentEvidence" --> RP["Result Processor"]
    CO <-- "8 AnalysisContext / AnalysisResult" --> AN["Result Analysis"]
    CO -- "9 StopDecision, 10 FinalReport" --> PG

    RU & PL & AN -- "read-only tools" --> TL["Tool layer<br/>SQL, metrics, optimization, RAG"]
    TL --> CH[("ChromaDB")]
    TL -- "campaign-scoped views" --> PG
    TL -.-> PM
    PW -- "deployments" --> PG
    PV -- "decisions, reservations" --> PG
    EX -- "executions" --> PG
    RP -- "evidence" --> PG
    PW -- "containers" --> SB["Sandbox: target + k6"]
    EX -- "k6 job" --> SB
    SB -. "cAdvisor (optional)" .-> PM[("Prometheus")]
    EX -- "script, summary, log" --> GCS[("GCS<br/>raw metrics, logs, artifacts")]
    RP --> GCS
    RP -. "PromQL (optional)" .-> PM
    PG -- "status, events, report" --> API
    API --> UI
    SV["Supervisor"] -- "stop, deadlines, cleanup" --> SB
    SV <--> PG
```

## 3. One round of the loop (steps 4 to 9)

```mermaid
sequenceDiagram
    autonumber
    participant CO as Coordinator
    participant DB as PostgreSQL
    participant PL as Planning Agent
    participant PV as Policy Validator
    participant EX as Executor
    participant SB as Sandbox (target + k6)
    participant RP as Result Processor
    participant AN as Analysis Agent

    CO->>DB: load spec, plan, valid evidence, critic feedback, remaining budget
    CO->>PL: PlanningContext
    PL-->>CO: PlanningResult (updated plan + ExperimentProposal)
    CO->>DB: save plan, proposal, experiment, status POLICY_CHECK
    CO->>PV: proposal + CampaignState + PlatformState + policy
    PV->>DB: lock campaign, reserve budget, save decision
    PV-->>CO: PolicyDecision (APPROVED, AuthorizedExperiment)
    CO->>DB: status EXECUTING
    CO->>EX: submit(AuthorizedExperiment)
    EX->>EX: verify target authorization
    EX->>SB: start k6 job (execution_id)
    EX->>DB: execution SUBMITTED
    loop every 5 s (separate steps)
        CO->>EX: monitor(execution_id)
        EX->>DB: execution RUNNING
    end
    SB-->>EX: k6 exits, summary.json
    EX->>DB: execution SUCCEEDED, artifact references
    CO->>RP: ExecutionResult + AuthorizedExperiment + spec
    RP->>DB: ExperimentEvidence (VALID, SLO pass or fail)
    RP-->>CO: ExperimentEvidence
    CO->>DB: commit budget usage, status ANALYZING
    CO->>CO: deterministic Estimate from valid evidence
    CO->>AN: AnalysisContext
    AN-->>CO: AnalysisResult (findings, hypotheses, critic feedback)
    CO->>DB: save analysis, status EVALUATING
    CO->>CO: Stop Evaluator
    CO->>DB: save StopDecision, then PLANNING (continue) or TEARING_DOWN (stop)
```

## 4. Lineage: which contract lands where

| Contract | Produced by | Persisted by | Stored in |
|---|---|---|---|
| `CampaignRequest` (inputs) | API | API | `campaigns.intent`, `campaigns.partial_spec`, `campaign_messages` |
| `RequestUnderstandingResult` | Request Understanding | Coordinator | `campaign_specs.understanding`, questions in `campaign_messages` |
| `CampaignSpec` | Request Understanding (or the user) | Coordinator | `campaign_specs.spec` (versioned) |
| `CampaignValidationResult` | Request Validator | Coordinator | `campaign_specs.validation`, `campaign_specs.validation_decision` |
| `ProvisioningSpec`, `Deployment` | Coordinator, Provisioning Worker | Provisioning Worker | `deployments` |
| `PlanningResult` (`CampaignPlan`, `ExperimentProposal`) | Planning | Coordinator | `campaigns.plan`, `experiment_proposals`, `experiments` |
| `PolicyDecision`, `AuthorizedExperiment` | Policy Validator | Policy Validator | `policy_decisions`, `budget_reservations`, `executions.authorized` |
| `ExecutionResult` | Executor | Executor | `executions`; raw files in GCS |
| `ExperimentEvidence` | Result Processor | Result Processor | `evidence` (columns + `body`); `resources.json` in GCS |
| `AnalysisResult` | Result Analysis | Coordinator | `analyses` |
| `StopDecision`, `Estimate` | Stop Evaluator | Coordinator | `stop_evaluations` |
| `FinalReport` | Coordinator | Coordinator | `campaign_reports` |
| `AgentCallRecord` | Agent runtime | Coordinator (callbacks) | `agent_calls`, `budget_reservations` (`llm_tokens`) |
| `CampaignEvent` | API, Coordinator, Harness, Supervisor | each writer | `campaign_events` |

## 5. Where data lives

| Store | Contents | Written by | Read by |
|---|---|---|---|
| PostgreSQL | Users, sessions, targets, campaign state, all contract outputs (summaries and decisions), budgets, events | API, Coordinator, Harness, Supervisor, ingest | API, Coordinator, Harness, tool layer (read-only views) |
| GCS (local folder in development) | Raw metrics, logs and artifacts: k6 scripts, summaries, logs; resource series per execution | Executor, Result Processor | Result Processor, API (downloads) |
| Prometheus (optional) | Target and generator CPU and memory time series (cAdvisor) | Prometheus scraping | Result Processor, `query_metrics` |
| ChromaDB | Embedded document chunks | ingest | `search_knowledge` |
| Vertex AI | Nothing stored by us; calls only | | |
