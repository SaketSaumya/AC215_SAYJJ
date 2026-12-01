# Database

ATLAS keeps its data in two stores ([D21](decisions.md#d21-postgresql--mongodb-history-from-the-evidence-store)):

- **PostgreSQL** holds the coordinator's transactional state: users, sessions, platform settings, targets, campaigns and the event log. Access: SQLAlchemy 2.0 Core (asyncpg) in `shared/persistence/atlas_persistence/schema.py`; schema changes are Alembic migrations in `atlas_persistence/migrations/`.
- **MongoDB** is the **evidence store**: one document per experiment (proposal, policy decisions, runs, evidence, analysis feedback), plus planning results, deployments and final reports (`atlas_persistence/documents.py`). The Planning Agent's history is read from it (`atlas_persistence/history.py`).

GCS (a local folder in development) will hold large artifacts (raw k6 output, logs), Prometheus (optional) resource time series, and ChromaDB the RAG embeddings ([dataflow.md](dataflow.md#5-where-data-lives)). Owner: Saumya Saket.

## 0. Implemented in MS2

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ campaigns : owns
    users ||--o{ targets : registers
    campaigns ||--o{ campaign_events : logs

    users {
        text id PK "dev-user, or google:sub"
        text email UK
        text display_name
        text role "user | admin"
        text auth_provider "dev | google"
        text auth_subject
        text hosted_domain "Workspace hd"
        timestamptz created_at
    }
    user_sessions {
        text id PK
        text user_id FK
        text token_hash UK "SHA-256 only"
        timestamptz created_at
        timestamptz expires_at
        timestamptz last_seen_at "idle timeout"
        timestamptz revoked_at
    }
    platform_settings {
        text key PK "launches_enabled"
        jsonb value
        text updated_by FK
        timestamptz updated_at
    }
    targets {
        text id PK "quickpizza (seed)"
        text owner_id FK "null = shared"
        text name
        jsonb target "atlas_contracts Target"
        bool approved
    }
    campaigns {
        text id PK
        text owner_id FK
        text session_id "one conversation"
        int campaign_index
        text title
        text target "image or URL"
        text objective
        text status
        text phase
        text stop_reason
        int iteration
        timestamptz stop_requested_at
        timestamptz next_run_at "claim order"
        text lease_owner
        timestamptz lease_expires_at
        int row_version "optimistic concurrency"
        jsonb state "CampaignRecord"
        timestamptz created_at
        timestamptz finished_at
    }
    campaign_events {
        bigint seq PK "UI polls ?after="
        text campaign_id FK
        timestamptz ts
        text type
        text level
        text message
        jsonb data
    }
```

| MongoDB collection (`atlas`) | `_id` | One document per | Written by | Read by |
|---|---|---|---|---|
| `experiments` | experiment id | experiment: `spec` (ExperimentSpec), `justification`, `policy_decisions`, `runs` (ExecutionRecord summaries), `evidence`, `feedback`, `analysis` | coordinator (after every step) | `HistoryReader` → `PlanningContext.history`; later agents' tools (user `atlas_agent_ro`) |
| `planning_results` | `<campaign>:<n>` | planning call: PROPOSE / STOP / FAILED with critique | coordinator | debugging, evaluation |
| `deployments` | `<deployment>:<attempt>` | round deployment: Compose proposal, authorized bundle, worker result, endpoints | coordinator | debugging, cleanup audits |
| `reports` | campaign id | final report | coordinator | report downloads |

Indexes: `campaigns (next_run_at) WHERE status='ACTIVE'` (claim), `(owner_id, created_at DESC)` (lists), `(session_id)`; `campaign_events (campaign_id, seq)`; `user_sessions (user_id)` (signing a user out everywhere); MongoDB `experiments (campaign_id, iteration)`, `planning_results (campaign_id, index)`, `deployments (campaign_id, iteration)`.

The full relational model below is the longer-term target (rounds, runs, policy decisions and budget reservations as their own tables once the Policy Validator and harness services write their own records); in MS2 those live inside `campaigns.state` and the MongoDB documents.

## 1. Target relational model (later milestones)

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ campaigns : owns
    users ||--o{ targets : registers
    targets ||--o{ campaigns : "tested by"
    targets ||--o{ documents : "described by"
    campaigns ||--o| request_drafts : "has draft"
    campaigns ||--o{ campaign_messages : has
    campaigns ||--|{ campaign_specs : "has versions"
    campaigns ||--o{ rounds : "has rounds"
    rounds ||--o{ planning_results : "branch A"
    rounds ||--o| experiments : "branch A"
    rounds ||--o{ deployments : "branch B"
    experiments ||--o{ runs : "attempted as"
    runs ||--o| policy_decisions : "authorized by"
    deployments ||--o{ runs : "serves"
    runs ||--o| evidence : produces
    campaigns ||--o{ stop_decisions : has
    campaigns ||--o| campaign_reports : has
    campaigns ||--o{ budget_reservations : holds
    runs ||--o{ budget_reservations : uses
    campaigns ||--o{ agent_calls : records
    campaigns ||--o{ campaign_events : logs

    users {
        uuid id PK
        text email UK
        text display_name
        text role "user | admin"
        text auth_provider "dev | google"
        text auth_subject
        timestamptz created_at
    }
    user_sessions {
        uuid id PK
        uuid user_id FK
        text token_hash UK
        timestamptz expires_at
        timestamptz revoked_at
    }
    platform_settings {
        text key PK
        jsonb value "e.g. launches_enabled"
        uuid updated_by FK
        timestamptz updated_at
    }
    targets {
        uuid id PK
        uuid owner_id FK
        text name
        text type "IMAGE | ENDPOINT | REPOSITORY"
        text link
        jsonb service "ServiceConfig"
        bool approved
    }
    documents {
        uuid id PK
        uuid target_id FK "null = shared"
        text doc_type "api_spec | readme | runbook | k6_docs"
        text title
        text source_uri
        text content_hash
        int chunk_count
        text status
    }
    campaigns {
        uuid id PK
        uuid owner_id FK
        uuid target_id FK
        text status "ACTIVE | FINISHED | FAILED | CANCELLED"
        text phase "CampaignPhase"
        text stop_reason
        int iteration
        int current_spec_version
        int approved_spec_version
        jsonb remaining_budget "Budget"
        jsonb current_service "ServiceConfig"
        int consecutive_replans
        int consecutive_failed_experiments
        timestamptz stop_requested_at
        text lease_owner
        timestamptz lease_expires_at
        timestamptz next_run_at
        int row_version
        timestamptz created_at
        timestamptz finished_at
    }
    request_drafts {
        uuid campaign_id PK
        int round
        jsonb draft "RequestDraft"
        timestamptz updated_at
    }
    campaign_messages {
        uuid id PK
        uuid campaign_id FK
        text role "user | agent | system"
        text content
        jsonb data "questions, spec fragment"
        timestamptz created_at
    }
    campaign_specs {
        uuid campaign_id PK
        int version PK
        jsonb spec "CampaignSpec"
        jsonb validation "CampaignValidationResult"
        text validation_type "ACCEPTED | BLOCKED | REJECTED"
        timestamptz approved_at
        uuid approved_by FK
    }
    rounds {
        uuid id PK
        uuid campaign_id FK
        int iteration "unique with campaign_id"
        text planning "PLANNING to AUTHORIZED, STOPPED, FAILED"
        text provisioning "GENERATING to READY, FAILED, CANCELLED"
        uuid experiment_id FK
        uuid deployment_id FK
        uuid run_id FK
        int provision_attempt
        timestamptz started_at
        timestamptz joined_at
    }
    planning_results {
        uuid id PK
        uuid campaign_id FK
        uuid round_id FK
        int iteration
        text type "PROPOSE | STOP | FAILED"
        jsonb result "PlanningResult"
        jsonb critiques "Critique list"
        timestamptz created_at
    }
    experiments {
        uuid id PK "experiment_id"
        uuid campaign_id FK
        int iteration
        text status "PROPOSED to CANCELLED"
        jsonb spec "ExperimentSpec"
        jsonb justification
        jsonb feedback "ExperimentFeedback"
        jsonb analysis "AnalysisResult"
        timestamptz created_at
    }
    runs {
        uuid id PK "run_id"
        uuid experiment_id FK
        uuid campaign_id FK
        uuid deployment_id FK
        int attempt
        text status "ExecutionStatus"
        jsonb authorized_plan "AuthorizedPlan"
        jsonb job_reference
        jsonb raw_results "RawExecutionResults"
        text target_endpoint
        timestamptz created_at
        timestamptz started_at
        timestamptz finished_at
        timestamptz deadline_at
    }
    policy_decisions {
        uuid id PK "decision_id"
        uuid experiment_id FK
        int attempt "unique with experiment_id"
        uuid run_id FK "null unless APPROVED"
        text status "APPROVED | REJECTED | DEFERRED"
        text reason
        jsonb violations
        text policy_version
        timestamptz created_at
    }
    deployments {
        uuid id PK "deployment_id"
        uuid round_id FK
        uuid campaign_id FK
        int attempt
        text namespace
        text deployment_name
        text service_name
        jsonb proposal "ProvisioningResult"
        jsonb validation "DeploymentValidationResult"
        uuid reservation_id FK "service CPU and memory"
        text bundle_uri "GCS manifests"
        text bundle_sha256
        jsonb service "ServiceConfig applied"
        text status "PROPOSED | APPROVED | READY | FAILED | CLEANED"
        text service_endpoint
        timestamptz ready_at
        timestamptz cleaned_at
    }
    evidence {
        uuid run_id PK
        uuid experiment_id FK
        uuid campaign_id FK
        text execution_status
        text quality "VALID | PARTIAL | INVALID"
        text slo_status "PASS | FAIL | NOT_EVALUATED"
        float offered_rps
        float achieved_rps
        float latency_p95_ms
        float latency_p99_ms
        float error_rate
        float cpu_cores_max
        jsonb body "ExperimentEvidence"
        timestamptz started_time
        timestamptz ended_time
    }
    stop_decisions {
        uuid id PK
        uuid campaign_id FK
        int iteration
        text decision "CONTINUE | STOP"
        text reason
        jsonb estimate "Estimate"
        timestamptz created_at
    }
    campaign_reports {
        uuid campaign_id PK
        jsonb report "FinalReport"
        text report_uri "GCS copy"
        timestamptz created_at
    }
    budget_reservations {
        uuid id PK
        uuid campaign_id FK
        uuid run_id FK "nullable"
        uuid deployment_id FK "nullable"
        text resource "experiments, runtime, cost, tokens, cpu, memory, run_slot"
        numeric amount
        text status "reserved | committed | released"
        timestamptz expires_at
        timestamptz settled_at
    }
    agent_calls {
        uuid id PK
        uuid campaign_id FK
        text agent
        text model
        int input_tokens
        int output_tokens
        int latency_ms
        text status
        timestamptz created_at
    }
    campaign_events {
        bigint seq PK
        uuid campaign_id FK
        timestamptz ts
        text type
        text level
        text message
        jsonb data
    }
```

## 2. Who writes what

The Coordinator owns campaign state and writes it from `coordinator-service`. Harness components own their operation state and write it from `harness-service`. Both use `shared/persistence`, but each table has one writing service ([D12](decisions.md#d12-who-persists-what)). `agents-service` never writes: its tools connect with the read-only role `atlas_agent_ro`.

| Table | Public API (coordinator-service) | Workflow (coordinator-service) | Harness (harness-service) | Supervisor (placement open) | ingest (optional) |
|---|---|---|---|---|---|
| `users`, `user_sessions` | ✔ | | | expire | |
| `platform_settings` | ✔ kill switch | | | | |
| `targets`, `documents` | ✔ | | | | ✔ status |
| `campaigns` | ✔ create, stop flag, approve or decline | ✔ phase, status, counters, budget, lease | | ✔ stop, lease release | |
| `request_drafts`, `campaign_messages`, `campaign_specs` | ✔ answers, approval | ✔ | | | |
| `rounds`, `planning_results`, `experiments` (spec, feedback, analysis), `stop_decisions`, `campaign_reports` | | ✔ | | | |
| `experiments.status` | | ✔ `PROPOSED` | ✔ later statuses | ✔ `CANCELLED` | |
| `policy_decisions`, `budget_reservations` | | ✔ commit and release usage | ✔ Policy Validator | ✔ release | |
| `runs` | | ✔ sub-step | ✔ Policy Validator creates; Executor updates | ✔ cancel, time out | |
| `deployments` | | ✔ row and proposal (agent output) | ✔ manifest validation (incl. service reservation), Provisioning Worker | ✔ cleanup | |
| `evidence` | | | ✔ Result Processor | | |
| `agent_calls` | | ✔ usage returned by agents-service | | | |
| `campaign_events` | ✔ | ✔ | ✔ | ✔ | |

## 3. Key rules

**Multiple users.** Every user-owned row reaches an `owner_id`. Repositories filter by the current user; admins bypass the filter.

**Sessions.** A random 256-bit token is sent as an `HttpOnly` cookie or a bearer token. Only its SHA-256 hash is stored. Sessions expire after 7 days and can be revoked; a user can have several at once.

**Budget and resources.** `remaining = limit − reserved − committed`, per campaign and resource. Two reservations are made in each round, matching the two parallel branches, each in one transaction holding a lock on the campaign row:
- **Branch A:** the Policy Validator reserves experiment count, runtime, generator CPU and memory, and a run slot.
- **Branch B:** manifest validation reserves the service's CPU and memory. Platform-wide availability (CPU, memory, run slots across all users) is computed from open reservations. A reservation expires at `expires_at` unless the run has started. When the run ends, its usage is committed and the rest released.

**Idempotency.**
- `policy_decisions (experiment_id, attempt)` is unique.
- `deployments.id` names the Deployment and Service, and `runs.id` names the k6 Job, so repeated calls find the existing objects.
- `rounds (campaign_id, iteration)` is unique.
- `evidence.run_id` is the primary key.
- `campaign_specs (campaign_id, version)` is unique.

**Optimistic concurrency.** `campaigns.row_version` is checked on every Coordinator commit.

**Read-only access for agent tools.** `query_experiment_evidence` connects as the role `atlas_agent_ro`, which can only `SELECT` from the views `v_experiments`, `v_evidence` and `v_feedback`. Each view filters on `current_setting('atlas.campaign_id')`, which the tool sets inside a read-only transaction with a 2-second statement timeout and a row limit.

**Events.** `campaign_events.seq` is a `bigserial`; the UI polls with `?after=<seq>`.

## 4. Indexes

| Index | Purpose |
|---|---|
| `campaigns (next_run_at) WHERE status = 'ACTIVE' AND phase IN (working phases)` | Coordinator claim |
| `campaigns (owner_id, created_at DESC)` | History screen |
| `runs (status, deadline_at) WHERE status IN ('SUBMITTED','RUNNING')` | Monitoring and deadlines |
| `deployments (status, ready_at) WHERE status <> 'CLEANED'` | Cleanup recovery, idle deployments |
| `budget_reservations (status, expires_at)` and `(campaign_id, resource, status)` | Expiry and budget sums |
| `evidence (campaign_id, quality)` | Charts, estimates, agent context |
| `campaign_events (campaign_id, seq)` | UI polling |
| `users (auth_provider, auth_subject)` unique | Sign-in |

## 5. Migrations, seed data and retention

- Every schema change is an Alembic migration in the same PR as the model change; Saumya reviews schema changes. The `migrate` job (Compose service `migrate`, or `python -m atlas_persistence.migrate`) runs before the other processes. MongoDB needs no migrations; indexes are created on first use.
- Development seed data (migration `0001_initial`): `dev-user`, `admin`, QuickPizza as an approved image target, and `launches_enabled = true`. MongoDB users `atlas` (read/write) and `atlas_agent_ro` (read-only) come from `infra/compose/mongo-init/`.
- Campaigns and evidence are kept for the life of the project and form the history that agents query. Raw artifacts in GCS move to cheaper storage after 30 days.
