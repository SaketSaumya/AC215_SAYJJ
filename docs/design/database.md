# Database

PostgreSQL holds all campaign state, configuration and aggregated results. Prometheus holds time series, GCS (or a local folder) holds raw artifacts, and ChromaDB holds RAG embeddings ([dataflow.md](dataflow.md#5-where-data-lives)). Access is through SQLAlchemy 2.0 models and repositories in `atlas/db/`. The schema is managed with Alembic migrations.

Contract objects are stored whole as JSONB, and fields that are filtered, sorted or plotted are also typed columns ([D15](decisions.md#d15-jsonb-plus-promoted-columns)).

## 1. Entity-relationship diagram

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ targets : owns
    users ||--o{ campaigns : owns
    users ||--o{ documents : uploads
    targets ||--o{ campaigns : "tested by"
    targets ||--o{ documents : "described by"
    campaigns ||--o{ campaign_messages : has
    campaigns ||--|{ campaign_specs : "has versions"
    campaigns ||--o{ deployments : runs
    campaigns ||--o{ experiment_proposals : has
    experiment_proposals ||--o{ policy_decisions : "checked by"
    policy_decisions ||--o| experiments : authorizes
    experiments ||--|{ trials : "executed as"
    trials ||--o| evidence : produces
    campaigns ||--o{ analyses : has
    campaigns ||--o{ budget_reservations : holds
    trials ||--o{ budget_reservations : uses
    campaigns ||--o{ agent_calls : records
    campaigns ||--o{ campaign_events : logs

    users {
        uuid id PK
        text email UK
        text display_name
        text role "user | admin"
        text auth_provider "dev | google"
        text auth_subject "external id"
        timestamptz created_at
        timestamptz last_login_at
    }
    user_sessions {
        uuid id PK
        uuid user_id FK
        text token_hash UK
        timestamptz created_at
        timestamptz expires_at
        timestamptz revoked_at
        text user_agent
    }
    platform_settings {
        text key PK
        jsonb value
        uuid updated_by FK
        timestamptz updated_at
    }
    targets {
        uuid id PK
        uuid owner_id FK
        text name
        text kind "image | git"
        jsonb target "TargetSpec"
        bool approved
        uuid approved_by FK
        timestamptz created_at
    }
    documents {
        uuid id PK
        uuid owner_id FK
        uuid target_id FK "null = shared"
        text doc_type "api_spec | readme | runbook | k6_docs"
        text title
        text source_uri
        text content_hash
        int chunk_count
        text status "pending | ingested | failed"
        timestamptz ingested_at
    }
    campaigns {
        uuid id PK
        uuid owner_id FK
        uuid target_id FK
        text title
        text status "CampaignStatus"
        text outcome "final status while TEARING_DOWN"
        text intent
        jsonb partial_spec
        int current_spec_version
        int approved_spec_version
        int iteration
        text strategy
        timestamptz stop_requested_at
        text stop_reason
        text lease_owner
        timestamptz lease_expires_at
        timestamptz next_run_at
        int row_version
        text error
        timestamptz created_at
        timestamptz updated_at
        timestamptz finished_at
    }
    campaign_messages {
        uuid id PK
        uuid campaign_id FK
        text role "user | agent | system"
        text content
        jsonb data "questions, options"
        timestamptz created_at
    }
    campaign_specs {
        uuid campaign_id PK
        int version PK
        jsonb spec "CampaignSpec"
        text source "agent | user | limit_change"
        jsonb understanding "RequestUnderstandingResult"
        jsonb validation "CampaignValidationResult"
        bool valid
        timestamptz approved_at
        uuid approved_by FK
        timestamptz created_at
    }
    deployments {
        uuid id PK
        uuid campaign_id FK
        text backend
        text status "DeploymentStatus"
        jsonb spec "ProvisioningSpec"
        text endpoint_url
        jsonb handle
        timestamptz ready_at
        timestamptz terminated_at
        text error
        timestamptz created_at
    }
    experiment_proposals {
        uuid id PK
        uuid campaign_id FK
        int iteration
        jsonb proposal "ExperimentProposal"
        jsonb planning "PlanningResult minus proposal"
        text status "proposed | authorized | revise | rejected | deferred"
        timestamptz created_at
    }
    policy_decisions {
        uuid id PK
        uuid proposal_id FK
        text outcome
        jsonb violations
        text policy_version
        timestamptz created_at
    }
    experiments {
        uuid id PK
        uuid campaign_id FK
        uuid proposal_id FK
        uuid decision_id FK
        int repetitions
        text status
        timestamptz created_at
    }
    trials {
        uuid id PK "trial_id"
        uuid experiment_id FK
        uuid campaign_id FK
        int repetition
        int attempt
        text status "TrialStatus"
        jsonb authorized "AuthorizedExperiment"
        jsonb handle "ExecutionHandle"
        jsonb result "ExecutionResult"
        timestamptz launched_at
        timestamptz deadline_at
        timestamptz finished_at
    }
    evidence {
        uuid trial_id PK
        uuid campaign_id FK
        float offered_rps
        float achieved_rps
        float latency_p50_ms
        float latency_p95_ms
        float latency_p99_ms
        float error_rate
        float target_cpu_cores_max
        bool generator_limited
        bool slo_pass
        text validity
        jsonb body "ExperimentEvidence"
        timestamptz window_start
        timestamptz window_end
    }
    analyses {
        uuid id PK
        uuid campaign_id FK
        int iteration
        text objective_status
        bool is_final
        jsonb result "AnalysisResult"
        timestamptz created_at
    }
    budget_reservations {
        uuid id PK
        uuid campaign_id FK
        uuid trial_id FK "nullable"
        text resource "BudgetResource"
        numeric amount
        text status "reserved | committed | released"
        timestamptz created_at
        timestamptz settled_at
    }
    agent_calls {
        uuid id PK
        uuid campaign_id FK
        text agent
        text model
        int input_tokens
        int output_tokens
        int reserved_tokens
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

Only the processes below write. Components never touch the database directly ([D12](decisions.md#d12-pure-components-the-coordinator-persists)).

| Table | `api` | `coordinator` | `supervisor` | `ingest` |
|---|---|---|---|---|
| `users`, `user_sessions` | ✔ sign-in, sign-out | | expire sessions | |
| `platform_settings` | ✔ admin kill switch | | | |
| `targets` | ✔ create (admin approves) | | | |
| `documents` | ✔ upload record | | | ✔ ingestion status |
| `campaigns` | ✔ create; set `stop_requested_at`; approval moves status | ✔ status, iteration, strategy, lease | ✔ stop and deadline transitions, lease release | |
| `campaign_messages` | ✔ user answers | ✔ agent questions | | |
| `campaign_specs` | ✔ `approved_at`, `approved_by` | ✔ new versions, validation | | |
| `deployments` | | ✔ | ✔ teardown | |
| `experiment_proposals`, `policy_decisions`, `experiments`, `trials`, `evidence`, `analyses` | | ✔ | ✔ cancel trials | |
| `budget_reservations` | | ✔ (via Policy Validator) | ✔ release on stop | |
| `agent_calls` | | ✔ (agent callbacks) | | |
| `campaign_events` | ✔ | ✔ | ✔ | |

## 3. Key rules

**Ownership and multiple users.** Every user-owned table has `owner_id` (or reaches it through `campaign_id`). Repository functions take the current user and filter by owner; admins bypass the filter. A user only ever sees their own campaigns.

**Sessions.** A session token is a random 256-bit value sent to the browser as an `HttpOnly` cookie (and accepted as a bearer token for scripts). Only its SHA-256 hash is stored. Sessions expire after 7 days and can be revoked. A user may have several active sessions (several browsers), and many users can be active at once.

**Budget accounting.** For each campaign and resource: `remaining = limit − Σ(reserved) − Σ(committed)`. The limit comes from the approved spec. Reserving locks the campaign row (`SELECT … FOR UPDATE`) inside the Coordinator's transaction, so two trials cannot both take the last unit. Once a trial finishes, its reservation is committed with the actual amount (for example the real runtime). On stop, open reservations are released.

**Optimistic concurrency.** `campaigns.row_version` increases on every update. A step's commit includes `WHERE row_version = :seen`; if another process changed the row, the step is discarded and retried.

**Idempotency.**
- `trials.id` is unique and used to name containers and Jobs, so a repeated launch finds the existing container instead of starting a second one.
- `(experiment_id, repetition, attempt)` is unique.
- `campaign_specs (campaign_id, version)` is unique.

**Events.** `campaign_events.seq` is a `bigserial`, so the UI can poll with "everything after N". The table is append-only.

## 4. Indexes

| Index | Purpose |
|---|---|
| `campaigns (next_run_at) WHERE status IN (active statuses)` | Coordinator claim query |
| `campaigns (owner_id, created_at DESC)` | History screen |
| `campaigns (lease_expires_at) WHERE lease_owner IS NOT NULL` | Supervisor lease sweep |
| `trials (status, deadline_at) WHERE status IN ('launching','running')` | Polling and deadline enforcement |
| `campaign_events (campaign_id, seq)` | UI polling |
| `budget_reservations (campaign_id, resource, status)` | Budget sums |
| `evidence (campaign_id)` | Charts and agent context |
| `users (auth_provider, auth_subject)` unique | Sign-in lookup |

## 5. Migrations and seed data

- Every schema change is an Alembic migration in `atlas/db/migrations/`, in the same PR as the model change. Saumya reviews schema changes.
- `docker-entrypoint.sh migrate` runs `alembic upgrade head` before the other processes start (a compose dependency locally, a Job in GKE).
- Seed data (`atlas/db/seed.py`, development only): the development user, an admin user, QuickPizza as an approved target, and `platform_settings.launches_enabled = true`.

## 6. Retention

Campaigns and their evidence are kept for the life of the project; they form the experiment history that agents retrieve. Raw artifacts in GCS move to a cheaper storage class after 30 days. `campaign_events` and `agent_calls` are kept with their campaign.
