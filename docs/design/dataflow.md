# Data Flow

How data enters ATLAS, moves between components and where it is stored. Contracts are defined in [contracts.md](contracts.md) and tables in [database.md](database.md).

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

```mermaid
flowchart TB
    UI["Frontend"] -- "1 request" --> API["API"]
    API -- "campaigns, messages,<br/>approvals, stop flag" --> PG[("PostgreSQL")]
    PG -- "claim" --> CO["Coordinator"]

    CO <-- "2 CampaignRequest / RequestUnderstandingResult" --> RU["Request Understanding"]
    CO <-- "3 CampaignSpec / CampaignValidationResult" --> RV["Request Validator"]
    CO <-- "4 ProvisioningSpec / Deployment" --> PW["Provisioning Worker"]
    CO <-- "5 PlanningContext / PlanningResult" --> PL["Planning"]
    CO <-- "6 ExperimentProposal / PolicyDecision" --> PV["Policy Validator"]
    CO <-- "7 AuthorizedExperiment / ExecutionResult" --> EX["Executor"]
    CO <-- "8 ExecutionResult / ExperimentEvidence" --> RP["Result Processor"]
    CO <-- "9 AnalysisContext / AnalysisResult" --> AN["Result Analysis"]

    RU & PL & AN -- "read-only tools" --> TL["Tool layer"]
    TL --> CH[("ChromaDB")]
    TL --> PG
    PW -- "containers" --> SB["Sandbox: target + k6"]
    EX -- "k6 trial" --> SB
    SB -- "cAdvisor" --> PM[("Prometheus")]
    EX -- "script, summary, log" --> GCS[("Artifact store")]
    RP --> GCS
    RP -- "PromQL" --> PM
    CO -- "all outputs, events" --> PG
    PG -- "status, events, results" --> API
    API --> UI
    SV["Supervisor"] -- "stop, deadlines, cleanup" --> SB
    SV <--> PG
```

## 3. One experiment iteration

```mermaid
sequenceDiagram
    autonumber
    participant CO as Coordinator
    participant DB as PostgreSQL
    participant PL as Planning Agent
    participant PV as Policy Validator
    participant EX as Executor
    participant SB as Sandbox (target + k6)
    participant PM as Prometheus
    participant RP as Result Processor
    participant AN as Analysis Agent

    CO->>DB: claim campaign (status PLANNING)
    CO->>DB: load spec, budget, evidence summaries, latest analysis
    CO->>PL: PlanningContext
    PL-->>CO: PlanningResult (ExperimentProposal)
    CO->>DB: save proposal, status POLICY_CHECK
    CO->>PV: proposal + CampaignState + PlatformState + policy
    PV->>DB: reserve budget (same transaction)
    PV-->>CO: PolicyDecision (AUTHORIZED, AuthorizedExperiment)
    CO->>DB: save decision, experiment, trials, status EXECUTING
    CO->>EX: submit(AuthorizedExperiment)
    EX->>SB: start k6 container (trial_id)
    EX-->>CO: ExecutionHandle
    loop every 5 s (separate steps)
        CO->>EX: poll(handle)
        EX-->>CO: RUNNING
    end
    SB-->>EX: k6 exits, summary.json
    EX-->>CO: ExecutionPoll(SUCCEEDED, ExecutionResult)
    CO->>DB: status PROCESSING
    CO->>RP: ExecutionResult + AuthorizedExperiment + spec
    RP->>PM: CPU and memory over the window
    RP-->>CO: ExperimentEvidence
    CO->>DB: save evidence, commit budget, status ANALYZING
    CO->>AN: AnalysisContext
    AN-->>CO: AnalysisResult
    CO->>DB: save analysis, apply stop rule, status PLANNING or TEARING_DOWN
```

## 4. Lineage: which contract lands where

| Contract | Produced by | Stored in |
|---|---|---|
| `CampaignRequest` (inputs) | API | `campaigns.intent`, `campaigns.partial_spec`, `campaign_messages` |
| `RequestUnderstandingResult` | Request Understanding | `campaign_specs.understanding`, questions in `campaign_messages` |
| `CampaignSpec` | Request Understanding (or the user) | `campaign_specs.spec` (versioned) |
| `CampaignValidationResult` | Request Validator | `campaign_specs.validation`, `campaign_specs.valid` |
| `ProvisioningSpec`, `Deployment` | Coordinator, Provisioning Worker | `deployments` |
| `PlanningResult`, `ExperimentProposal` | Planning | `experiment_proposals`, `campaigns.strategy` |
| `PolicyDecision` | Policy Validator | `policy_decisions`, `budget_reservations` |
| `AuthorizedExperiment` | Policy Validator | `experiments`, `trials.authorized` |
| `ExecutionHandle`, `ExecutionResult` | Executor | `trials.handle`, `trials.result`; raw files in the artifact store |
| `ExperimentEvidence` | Result Processor | `evidence` (columns + `body`); `resources.json` in the artifact store |
| `AnalysisResult` | Result Analysis | `analyses` |
| `AgentCallRecord` | Agent runtime | `agent_calls`, `budget_reservations` (`llm_tokens`) |
| `CampaignEvent` | API, Coordinator, Supervisor | `campaign_events` |

## 5. Where data lives

| Store | Contents | Written by | Read by |
|---|---|---|---|
| PostgreSQL | Users, sessions, targets, campaigns and all contract outputs, budgets, events | API, Coordinator, Supervisor, ingest | API, Coordinator, tool layer |
| Prometheus | Container CPU and memory time series (cAdvisor) | Prometheus scraping | Result Processor |
| Artifact store (local folder / GCS) | k6 scripts, summaries, logs; resource series per trial | Executor, Result Processor | Result Processor, API (downloads) |
| ChromaDB | Embedded document chunks | ingest | `search_knowledge` |
| Vertex AI | Nothing stored by us; calls only | | |
