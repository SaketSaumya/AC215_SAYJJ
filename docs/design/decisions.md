# Design Decisions

Each decision lists what we chose, what we rejected and why. Where a choice differs from the course tutorials, the justification is written so it can be given to course staff. Status values: **accepted** (team-agreed or confirmed by the component lead), **proposed** (needs team confirmation in the PR review).

| ID | Decision | Status |
|---|---|---|
| D1 | Four application containers: frontend, coordinator (public API + workflow), agents, harness | accepted (2026-10-14) |
| D2 | Course tooling: uv, black, flake8, pre-commit, pytest, GitHub Actions | accepted |
| D3 | Google ADK as the agent framework (replaces the OpenAI Agents SDK); the team's pseudocode maps onto it | accepted |
| D4 | Gemini as the only model provider ($300 GCP credits per member); `GEMINI_API_KEY` during development, Vertex AI later | accepted |
| D5 | Coordinator as a Postgres-backed state machine with leased steps | accepted |
| D6 | Independent Supervisor and layered kill switch | accepted |
| D7 | ATLAS provisions the service under test every round and cleans up after each experiment | accepted |
| D8 | Local milestone: Docker Compose for the service under test; Kubernetes (GKE) deferred | accepted (2026-10-15) |
| D9 | Reflex (Python) for the frontend (replaces Next.js) | superseded by D22 |
| D10 | One development user in MS2; schema ready for real sign-in and multi-user sessions | accepted |
| D11 | Status by polling an append-only event table | accepted |
| D12 | Who persists what: Coordinator owns campaign state, Harness owns execution state, agents are pure | accepted |
| D13 | RAG is optional for now: ChromaDB with `gemini-embedding-001`, owned by Akul, off by default | accepted |
| D14 | k6 summary for request metrics; Prometheus and cAdvisor optional for target resource metrics | accepted |
| D15 | Contracts stored as JSONB, with queryable fields promoted to columns | proposed |
| D16 | The team's workflow and design document are the source of truth | accepted |
| D17 | User-specified settings win; service CPU and memory come from coordinator defaults (`ServiceResources`) | accepted |
| D18 | Four agents, with an internal planner–critic–reviser loop in the Planning Agent | accepted |
| D19 | Planning and provisioning run in parallel; the Coordinator waits for both | accepted |
| D20 | One request can become several campaigns (one `CampaignSpec` each, shared target and total budget) | accepted (2026-10-14) |
| D21 | PostgreSQL for campaign state, MongoDB as the evidence store; the planner's history is read from the evidence store | accepted (2026-10-18) |
| D22 | React + TypeScript (Vite) for the frontend, from the team's Figma Make design (replaces Reflex) | accepted (2026-10-17) |

---

### D1. Four application containers

**Choice (accepted 2026-10-14).** One monorepo, four application containers, each with its own `pyproject.toml`, `uv.lock` and Dockerfile ([code-structure.md](code-structure.md)):

| Container | Contents | Talks to |
|---|---|---|
| `frontend` | React + TypeScript dashboard served by nginx ([D22](#d22-react-frontend)) | the coordinator's public API only |
| `coordinator-service` | Public FastAPI API, campaign workflow (state machine, parallel join, stop and report), HTTP clients for agents and harness | PostgreSQL, agents, harness |
| `agents-service` | All four reasoning agents, ADK/Gemini runtime, read-only tools, optional RAG | Vertex AI; PostgreSQL through a read-only role; optional ChromaDB |
| `harness-service` | Request Validator, Policy Validator, Provisioning Worker, Experiment Executor, Result Processor, Kubernetes helpers | PostgreSQL, Kubernetes, artifact store, optional Prometheus |

Shared code lives in libraries, not containers: `shared/contracts` (Pydantic contracts, used as HTTP request and response bodies), `shared/persistence` (models, repositories, migrations) and `shared/storage` (local folder and GCS). PostgreSQL, the optional ChromaDB and Prometheus, and the per-round target deployments and k6 Jobs are supporting or short-lived workloads, not application containers.

**Why.** Credentials stay where they are needed: Gemini in agents, Kubernetes in harness, public traffic in the coordinator. Each side can be built, tested, scaled and restarted independently, and the boundaries match the team's split between reasoning agents and the deterministic harness.

**Consequences.**
- The coordinator calls agents and harness over internal HTTP/JSON instead of in-process calls. Routes, timeouts, idempotency and long-running operations (submit, status, cancel) still need agreement ([open issue 29](open-issues.md#29-four-container-runtime-integration-2026-10-13)).
- The Supervisor's placement is open: it must keep working when the coordinator is down (issue 29).

**Superseded.** A modular monolith: one `src/api-service` image run as `api`, `coordinator` and `supervisor` processes (2026-10-11 draft).

### D2. Course tooling

**Choice.** `uv` with one `pyproject.toml` and `uv.lock` per service (shared libraries installed as packages); one Dockerfile per service, built from the repository root, with `docker-shell.sh` and `docker-entrypoint.sh`; `black` and `flake8` (line length 120) through `pre-commit`; `pytest` with `pytest-cov` and `pytest-asyncio`; GitHub Actions CI; credentials in a `secrets/` folder outside the repository; the `src/<service>/` layout. All of this follows the course tutorials (simple-translate, cheese-app, cheese-app-ci-cd).

**Rejected.** Poetry, ruff and mypy. They work well, but they differ from what the course teaches, which makes course skills harder to apply and reviews harder for staff.

### D3. Google ADK for agents

**Choice.** Each reasoning agent is built with Google's Agent Development Kit (`google-adk`), taught in Lecture 6 (`dlops-io/llm-agent-google-adk`). Pydantic `output_schema` gives typed outputs, model callbacks enforce token budgets, and MCP tools are supported natively. Each agent is built from ADK `LlmAgent`s. The team's planning pseudocode is written in the OpenAI Agents SDK's style (`Agent`, `Runner.run`, `final_output_as`) and maps one-to-one onto ADK ([agents.md §2](agents.md#2-agent-package-layout)).

**Rejected.** The OpenAI Agents SDK (in the original team design). It needs an adapter (LiteLLM or an OpenAI-compatible endpoint) to call Gemini, its default tracing sends data to OpenAI and must be disabled, and the course does not teach it with Gemini.

**Why (for course staff).** We can use only Gemini, through our GCP credits. ADK is Google's framework built for Gemini on Vertex AI, authenticates with the same service account as the rest of our GCP stack, and is the agent framework taught in the course. Our deterministic Coordinator keeps control of the workflow; ADK runs only inside each agent invocation.

**Caveat.** Combining `output_schema` with tool calls in one request is supported natively only by newer models (Gemini 3.x). We use a Gemini 3.x model for agents that need both. The fallback is a separate formatting step whose output is validated with Pydantic.

### D4. Gemini on Vertex AI

**Choice.** All model calls go to Gemini on Vertex AI (`GOOGLE_GENAI_USE_VERTEXAI=TRUE`). The model is configured per agent through environment variables; the default follows the course (`gemini-3.1-flash-lite`). Embeddings use `gemini-embedding-001` (as in the course's llm-rag).

**Why.** Each team member has $300 of GCP credits and there are no OpenAI or Anthropic credits; one identity and billing account; the course uses the same models.

**Current state (2026-10-16).** The implemented agents call Gemini through `google-genai` with a `GEMINI_API_KEY` during development (default model `gemini-3.1-flash-lite`); switching to Vertex AI needs only configuration, not code changes.

### D5. Coordinator as a Postgres-backed state machine

**Choice.** Campaign state lives in Postgres. The workflow runtime in each `coordinator-service` replica runs as a background loop, separate from the API request handlers. It repeatedly claims one ready campaign (`SELECT … FOR UPDATE SKIP LOCKED`, plus a lease with an expiry), runs exactly one step for the campaign's current state, and commits the step's outputs, the new state and an event in one transaction. Long-running work never blocks: harness operations (deployment, k6 run) are submitted through the harness API and polled in later steps. Details: [coordinator.md](coordinator.md).

**Rejected.**

| Alternative | Why not |
|---|---|
| FastAPI background tasks | Work is lost when the API restarts; ties campaign execution to API scaling |
| Celery with Redis | Adds a broker; task queues fit short jobs, not multi-hour loops that wait for user approval |
| Temporal | Built for durable workflows, but it is substantial new infrastructure outside the course |
| Vertex AI Pipelines | Built for fixed batch DAGs; cannot loop adaptively or wait for a human |

**Why.** It meets every requirement in the architecture: it survives restarts (state and leases are in the database); it handles many concurrent campaigns (several coordinators share the work); every transition is recorded (audit trail); the steps are deterministic. It needs only Postgres, which we already run. Scaling the number of `coordinator` replicas on GKE also serves as the MS5 manual-scaling demonstration.

### D6. Independent Supervisor and layered kill switch

**Choice.** An independent Supervisor, separate from the coordinator workflow, handles user stop requests, the admin kill switch, deadlines, expired leases and reservations, and orphaned Kubernetes objects. Load also stops without ATLAS: every k6 run has a fixed duration and abort thresholds, every Job has `activeDeadlineSeconds`, and every namespace has a ResourceQuota.

**Why.** The human-defined rules require "an independent controller [that] handles user stop, health aborts and cleanup". A stop must work even if the coordinator is busy, stuck or down.

**Placement: open** ([open issue 29](open-issues.md#29-four-container-runtime-integration-2026-10-13)). Cancelling jobs and deleting deployments needs Kubernetes credentials, which only the harness holds, so those actions are harness operations whichever container runs the Supervisor.

### D7. ATLAS provisions the service under test every round

**Choice.** Following the team's diagram, every round deploys the service under test in branch B, in parallel with planning:

1. The Provisioning Agent generates Deployment and Service manifests for the approved image and the campaign's current service configuration.
2. The Provisioning Worker's `authorize` (Akul) checks them against the coordinator's context and local resource caps and authorizes the exact bundle (hash).
3. The Provisioning Worker applies the bundle and waits for readiness.
4. The Coordinator requests cleanup after the experiment, or after any failure.

The executor gets the endpoint from the deployment record, never from user input.

**Why.** Every experiment starts from a clean service, resources are admitted before they are used, and nothing is left running between rounds.

**Rejected.**
- One deployment for the whole campaign, started before planning (an earlier draft): it holds resources outside admission.
- Provisioning after policy approval (the previous draft): it serializes the round, so every round pays the startup time on top of planning (see D19).

### D8. Docker Compose for the local milestone; Kubernetes later

**Current decision (2026-10-15, Akul).** For the local milestone, the Provisioning Worker deploys the service under test with **Docker Compose** on the shared `atlas-local` network, with CPU and memory limits, a durable record per deployment and scoped cleanup ([lld/provisioning.md](lld/provisioning.md)). Kubernetes and GKE are deferred. The coordinator talks to the worker only through its contract (`authorize`, `deploy`, `get_status`, `cleanup`), so the backend can change later without workflow changes.

**Earlier plan (kept for reference).** The Provisioning Worker and the Executor talk to Kubernetes only. Development and CI use a local `kind` cluster (Kubernetes in Docker; the course covers local Kubernetes in Lecture 19). The cloud uses GKE. Each campaign gets a namespace with a `ResourceQuota` and a `NetworkPolicy`; targets are a Deployment and a Service; k6 runs as a Job with `activeDeadlineSeconds`.

**Rejected.** A plain-Docker backend for MS2 (the earlier plan). The team's manifests and Kubernetes client would have needed a second implementation.

### D9. Reflex for the frontend

**Superseded by [D22](#d22-react-frontend) (2026-10-17).** Kept for reference.

**Choice.** The dashboard is written in Python with Reflex, which compiles to a React app. It runs in its own container and talks to the backend only through the REST API ([api.md](api.md)).

**Rejected.** Next.js (in the original design, and the course's React tutorial). Every member builds the screens for their own components, and the whole team works in Python. Reflex keeps the stack in one language, so no one needs to learn a JavaScript framework, while still allowing the custom Figma design. Streamlit was considered: it is faster to start with, but hard to match to the Figma design and awkward for live dashboards.

**Why.** Because the frontend is a pure API client, changing it later does not affect the backend.

### D10. Users and sessions

**Choice.** MS2 has one seeded development user (`AUTH_MODE=dev`). Login still creates a real server-side session, so the flow is exercised end to end. The schema already has `users` (role, external identity) and `user_sessions`; every user-owned row has an `owner_id`, and every query is scoped by owner. Later, `AUTH_MODE=google` verifies a Google ID token instead.

### D11. Status by polling

**Choice.** Every state change appends a row to `campaign_events`. The UI polls `GET /campaigns/{id}` and `GET /campaigns/{id}/events?after=<seq>` every 2 seconds. Server-sent events can be added later from the same table without changing the backend design.

### D12. Who persists what

**Choice.** As in the decided workflow:

- The **Coordinator owns campaign state**: campaigns, request drafts, spec versions, messages, planning results, experiments with their feedback, stop decisions and reports. It also persists every agent output, including the Provisioning Agent's manifests.
- The **Harness owns operation state** and persists its own transitions, from `harness-service`, through `shared/persistence`:
  - the Policy Validator writes decisions, reservations and the new `runs` row;
  - the Provisioning Worker (`authorize`, `deploy`, `cleanup`) writes its deployment records;
  - the Executor writes `runs` (its `ExecutionRecord`);
  - the Result Processor writes `evidence`.
- **Agents are pure** (contract in, contract out) and never write. Their tools use a read-only database role from `agents-service`.

Using the same `shared/persistence` library does not grant shared write ownership: each table has one writing service ([database.md §2](database.md#2-who-writes-what)).

**Why.** It keeps state changes in the component responsible for them: a job's status is known first by the Executor, and a reservation must be atomic in the Policy Validator. Agents stay testable without a database. Every harness write is idempotent on its key (`(experiment_id, attempt)`, `deployment_id`, `run_id`), so a repeated Coordinator step is safe.

### D13. RAG, optional for now

**Choice.** RAG is **optional** for the current scope, as in the team diagram. Agents must work without it. When it is enabled (`RAG_ENABLED=true`), it uses ChromaDB (as in the course) with `gemini-embedding-001`, one collection with metadata filters for target and document type, and the `retrieve_knowledge` tool. Akul owns ingestion, the store and the tool. Details: [agents.md](agents.md#6-retrieval-rag-optional).

### D14. Metrics

**Choice.** Request metrics come from k6's end-of-test summary: offered and achieved load, latency percentiles and errors. They are always available. Target and generator resource metrics (Pod CPU and memory) come from the kubelet's cAdvisor endpoint, scraped by Prometheus. They are **optional**, as in the workflow: evidence is still valid without them.

### D15. JSONB plus promoted columns

**Choice (proposed).** Each contract object is stored whole as JSONB (validated by Pydantic on read and write), so contracts can evolve without a migration. Fields the system filters, sorts or plots (status, phase, iteration, latency percentiles, quality) are also stored as typed columns.

### D16. Source of truth for the workflow

**Choice.** The team's workflow diagram (2026-10-13, [ATLAS_Workflow_Parallel.webp](../reference/ATLAS_Workflow_Parallel.webp)) defines the flow. The design document (2026-10-12) defines the components and contract names. The earlier workflow PDF still defines the branch outcomes and failure paths. These design documents follow them, mark every addition with **(added)** in [contracts.md](contracts.md), and list conflicts and gaps in [open-issues.md](open-issues.md).

The flow:
- The Request Validator returns `ACCEPTED`, `BLOCKED` or `REJECTED`, and the user approves an accepted spec.
- The Planning Agent returns `PROPOSE`, `STOP` or `FAILED`.
- The Policy Validator returns `APPROVED`, `REJECTED` or `DEFERRED`.
- Each round runs planning and policy approval (branch A) in parallel with provisioning (branch B); the run starts when both are done, and cleanup follows every experiment.
- The Result Processor keeps execution status, quality and SLO results separate.
- The Analysis Agent returns feedback.
- The deterministic Stop Evaluator decides `CONTINUE` or `STOP`, and a final report follows.

### D17. User configuration takes precedence

**Choice.** Settings the user specifies are fixed for the whole campaign, provided they are within the platform limits: image or URL, port, workload, SLOs and limits. The shared `CampaignSpec` has no CPU or memory fields, so the coordinator supplies the service's resources (`ServiceResources`, default 0.5 CPU and 256 MiB, configurable) as the campaign's `current_service`. Because provisioning must not depend on the current planning run, the planner may change unset service fields only for **later rounds** (`service_change`, approved by the Policy Validator). The Request Validator rejects user settings outside the limits rather than changing them. Per-customer plans or contracts are out of scope; the platform policy is the only limit.

### D18. Four agents and an internal critic

**Choice.** The four agents are Request Understanding, Experiment Planning, Provisioning and Result Analysis. The Planning Agent runs its own planner → critic → reviser loop, with at most 2 revisions, before returning. The Result Analysis Agent's `ExperimentFeedback` (findings, hypotheses, recommendations) reaches the planner in the next round through the campaign history.

**Superseded.** An earlier draft used the Analysis Agent as the only critic, a single planning agent, and one deployment per campaign. The team design replaces all three.

### D19. Parallel planning and provisioning

**Choice.** From the team's diagram (2026-10-13), each round the Coordinator starts two branches at once and waits for both:
- **branch A:** the Planning Agent, then the Policy Validator;
- **branch B:** the Provisioning Agent, then manifest validation, then the Provisioning Worker.

The k6 run starts only when the experiment is authorized **and** the service is ready. The branch states are saved as a `RoundState`, so a restart resumes both branches.

**Why.** Model calls for planning and the service's startup time overlap instead of adding up, which shortens every round.

**Consequences.**
- The CPU and memory configuration must be known before planning finishes. It comes from the campaign, and planner changes apply only from the next round.
- Resources are admitted in two places: the Policy Validator for the experiment and the generator, manifest validation for the service.
- If planning stops, fails or is deferred for a long time, the deployment is cleaned up. These cases are listed in [workflow.md §4](workflow.md#4-joining-the-branches) and [open-issues.md](open-issues.md).

### D20. Several campaigns per request

**Choice (2026-10-14, Remi).** The Request Understanding Agent returns one `CampaignSpec` per campaign the user asked for (at most 5), sharing one target and one `total_budget_usd`; the Request Validator checks them together. The user approves the request once. The coordinator then runs `specs[0]` in the original campaign and creates one linked campaign per other spec (same `session_id`, `related_campaign_ids`), each with its own rounds, budget and report.

**Why.** Requests such as "test at 10 and 100 rps, and find the capacity" are common; splitting them in the agent keeps every downstream component working on exactly one campaign.

### D21. PostgreSQL + MongoDB, history from the evidence store

**Choice (2026-10-18).** Storage is split by what the data is:

| Store | Holds | Why this store |
|---|---|---|
| PostgreSQL 16 (SQLAlchemy 2.0 Core + asyncpg, Alembic) | users, user sessions, platform settings (kill switch), targets, campaigns (promoted columns + the full `CampaignRecord` as JSONB), `campaign_events` | Transactions, `FOR UPDATE SKIP LOCKED` leases, optimistic concurrency (`row_version`), foreign keys, ordered events: the coordinator's state machine (D5) |
| MongoDB 7 (PyMongo async) | the evidence store: one document per experiment (proposal, policy decisions, runs, evidence, analysis feedback), planning results with critiques, deployments with Compose files, final reports | Component outputs are large, nested and still changing (draft contracts); documents keep them whole without schema migrations, and agents read them with a read-only user |

After every saved step the coordinator mirrors the campaign into MongoDB (idempotent upserts keyed by experiment, deployment and campaign ids). Before each planning call it reads the campaign's history back from MongoDB (`atlas_persistence.history.HistoryReader`) and sends it as `PlanningContext.history` (`ExperimentSummary` entries: proposal, policy rejection, measured rates and latencies, SLO results, analysis findings). The same read-only reader can serve the agents' `query_experiment_evidence` tool.

**Why history is needed.** The planner chooses the next experiment from what earlier ones showed: a capacity search narrows the interval between the highest passing and the lowest failing rate, and a proposal the Policy Validator rejected must not be repeated. Without history every round looks like the first.

**Rejected.** PostgreSQL only (the earlier design): workable with JSONB, but every contract change becomes a migration and agents would need SQL views. MongoDB only: no row locks or transactional claims for several coordinator replicas.

**Consequences.** The campaign record in PostgreSQL stays the source of truth for the workflow; MongoDB is rebuilt from it on every step, so a failed mirror write is retried on the next claim and never loses campaign state. In MS2 the coordinator is the only writer of both stores.

### D22. React frontend

**Choice (2026-10-17, team).** The frontend is React 19 + TypeScript built with Vite and served by nginx, starting from the team's Figma Make design ("Performance Testing Platform Design"). It calls only the coordinator's public API (`/api/v1`), proxied by the dev server or nginx, so there is no CORS setup. Each member owns an API module and a panel folder (`src/frontend/README.md`).

**Why.** The Figma Make export is already React; reusing it keeps the design exact and saves rebuilding every screen in Reflex.

