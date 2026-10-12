# Design Decisions

Each decision lists what we chose, what we rejected and why. Where a choice differs from the course tutorials, the justification is written so it can be given to course staff. Status values: **accepted** (team-agreed or confirmed by the component lead), **proposed** (needs team confirmation in the PR review).

| ID | Decision | Status |
|---|---|---|
| D1 | Modular monolith: one backend codebase and image, three processes | accepted |
| D2 | Course tooling: uv, black, flake8, pre-commit, pytest, GitHub Actions | accepted |
| D3 | Google ADK as the agent framework (replaces the OpenAI Agents SDK) | accepted |
| D4 | Gemini on Vertex AI as the only model provider | accepted |
| D5 | Coordinator as a Postgres-backed state machine with leased steps | accepted |
| D6 | Independent Supervisor and layered kill switch | accepted |
| D7 | ATLAS provisions the service under test | accepted |
| D8 | MS2 runs targets and k6 in local Docker; GKE from MS3 | accepted |
| D9 | Reflex (Python) for the frontend (replaces Next.js) | accepted |
| D10 | One development user in MS2; schema ready for real sign-in and multi-user sessions | accepted |
| D11 | Status by polling an append-only event table | accepted |
| D12 | Who persists what: Coordinator owns campaign state, Harness owns execution state, agents are pure | accepted |
| D13 | RAG on ChromaDB with `gemini-embedding-001`, owned by Akul | accepted |
| D14 | k6 summary for request metrics; Prometheus and cAdvisor optional for target resource metrics | accepted |
| D15 | Contracts stored as JSONB, with queryable fields promoted to columns | proposed |
| D16 | The team's decided campaign workflow, with an approval gate and provisioning added | accepted |

---

### D1. Modular monolith

**Choice.** One Python package (`atlas`) in `src/api-service/`, built into one image. It runs as three processes from the same image: `api` (FastAPI), `coordinator` (campaign steps) and `supervisor` (kill switch, deadlines, cleanup). The frontend is a separate container. Targets and k6 run in short-lived containers created per campaign.

**Rejected.** One microservice per component (planner, validator, executor and so on). That would add network contracts, deployments and failure modes between components that always run together, for no scaling benefit at our size.

**Why.** Five developers can work in separate folders behind typed interfaces (see [code-structure.md](code-structure.md)) while sharing one build, one test suite and one deployment. The `coordinator` process can still scale out (D5).

### D2. Course tooling

**Choice.** `uv` with `pyproject.toml` and `uv.lock`; one Dockerfile per service with `docker-shell.sh` and `docker-entrypoint.sh`; `black` and `flake8` (line length 120) through `pre-commit`; `pytest` with `pytest-cov` and `pytest-asyncio`; GitHub Actions CI; credentials in a `secrets/` folder outside the repository; the `src/<service>/` layout. All of this follows the course tutorials (simple-translate, cheese-app, cheese-app-ci-cd).

**Rejected.** Poetry, ruff and mypy. They work well, but they differ from what the course teaches, which makes course skills harder to apply and reviews harder for staff.

### D3. Google ADK for agents

**Choice.** Each reasoning agent is built with Google's Agent Development Kit (`google-adk`), taught in Lecture 6 (`dlops-io/llm-agent-google-adk`). Pydantic `output_schema` gives typed outputs, model callbacks enforce token budgets, and MCP tools are supported natively. Each agent is a single ADK `LlmAgent`; the planner–critic loop runs across rounds through the Coordinator (D16), not inside ADK.

**Rejected.** The OpenAI Agents SDK (in the original team design). It needs an adapter (LiteLLM or an OpenAI-compatible endpoint) to call Gemini, its default tracing sends data to OpenAI and must be disabled, and the course does not teach it with Gemini.

**Why (for course staff).** We can use only Gemini, through our GCP credits. ADK is Google's framework built for Gemini on Vertex AI, authenticates with the same service account as the rest of our GCP stack, and is the agent framework taught in the course. Our deterministic Coordinator keeps control of the workflow; ADK runs only inside each agent invocation.

**Caveat.** Combining `output_schema` with tool calls in one request is supported natively only by newer models (Gemini 3.x). We use a Gemini 3.x model for agents that need both. The fallback is a separate formatting step whose output is validated with Pydantic.

### D4. Gemini on Vertex AI

**Choice.** All model calls go to Gemini on Vertex AI (`GOOGLE_GENAI_USE_VERTEXAI=TRUE`). The model is configured per agent through environment variables; the default follows the course (`gemini-3.1-flash-lite`). Embeddings use `gemini-embedding-001` (as in the course's llm-rag).

**Why.** GCP credits; one identity and billing account; the course uses the same models.

### D5. Coordinator as a Postgres-backed state machine

**Choice.** Campaign state lives in Postgres. Each `coordinator` process repeatedly claims one ready campaign (`SELECT … FOR UPDATE SKIP LOCKED`, plus a lease with an expiry), runs exactly one step for the campaign's current state, and commits the step's outputs, the new state and an event in one transaction. Long-running work never blocks: the executor starts k6 and returns a handle, and later steps poll it. Details: [coordinator.md](coordinator.md).

**Rejected.**

| Alternative | Why not |
|---|---|
| FastAPI background tasks | Work is lost when the API restarts; ties campaign execution to API scaling |
| Celery with Redis | Adds a broker; task queues fit short jobs, not multi-hour loops that wait for user approval |
| Temporal | Built for durable workflows, but it is substantial new infrastructure outside the course |
| Vertex AI Pipelines | Built for fixed batch DAGs; cannot loop adaptively or wait for a human |

**Why.** It meets every requirement in the architecture: it survives restarts (state and leases are in the database); it handles many concurrent campaigns (several coordinators share the work); every transition is recorded (audit trail); the steps are deterministic. It needs only Postgres, which we already run. Scaling the number of `coordinator` replicas on GKE also serves as the MS5 manual-scaling demonstration.

### D6. Independent Supervisor and layered kill switch

**Choice.** The `supervisor` process, separate from the coordinators, handles user stop requests, the admin kill switch, deadlines, expired leases and orphaned containers. Load also stops without ATLAS: every k6 run has a fixed duration and abort thresholds, and every container or Job has a hard deadline.

**Why.** The human-defined rules require "an independent controller [that] handles user stop, health aborts and cleanup". A stop must work even if the coordinator is busy, stuck or down.

### D7. ATLAS provisions the service under test

**Choice.** The Coordinator decides when a target is deployed and torn down; the deterministic Provisioning Worker does the deployment, readiness check, reset and teardown. For Docker images the provisioning spec is built deterministically from the campaign spec. The Provisioning Agent is needed only for git repositories (after MS2). The executor gets the target URL from the deployment record, never from user input.

**Why.** Testing an externally running service would bypass isolation, resource limits and authorization. Taking the URL from the deployment record closes a guardrail gap.

### D8. Local Docker in MS2, GKE from MS3

**Choice.** In MS2, the Provisioning Worker and the Executor use the Docker API: each campaign gets an internal Docker network, a resource-limited target container and one k6 container per execution. In MS3, the same interfaces get a GKE backend: a namespace per campaign with a ResourceQuota and a NetworkPolicy, a Deployment and Service for the target, and a Job for each trial.

### D9. Reflex for the frontend

**Choice.** The dashboard is written in Python with Reflex, which compiles to a React app. It runs in its own container and talks to the backend only through the REST API ([api.md](api.md)).

**Rejected.** Next.js (in the original design, and the course's React tutorial). Every member builds the screens for their own components, and the whole team works in Python. Reflex keeps the stack in one language, so no one needs to learn a JavaScript framework, while still allowing the custom Figma design. Streamlit was considered: it is faster to start with, but hard to match to the Figma design and awkward for live dashboards.

**Why.** Because the frontend is a pure API client, changing it later does not affect the backend.

### D10. Users and sessions

**Choice.** MS2 has one seeded development user (`AUTH_MODE=dev`). Login still creates a real server-side session, so the flow is exercised end to end. The schema already has `users` (role, external identity) and `user_sessions`; every user-owned row has an `owner_id`, and every query is scoped by owner. Later, `AUTH_MODE=google` verifies a Google ID token instead.

### D11. Status by polling

**Choice.** Every state change appends a row to `campaign_events`. The UI polls `GET /campaigns/{id}` and `GET /campaigns/{id}/events?after=<seq>` every 2 seconds. Server-sent events can be added later from the same table without changing the backend design.

### D12. Who persists what

**Choice.** As in the decided workflow:

- The **Coordinator owns campaign state**: campaigns, spec versions, messages, proposals, experiments, analyses, stop evaluations and reports. It also persists every agent output.
- The **Harness owns experiment execution state** and persists its own transitions through repositories passed in by the Coordinator:
  - the Provisioning Worker writes `deployments`;
  - the Policy Validator writes decisions and atomic budget reservations;
  - the Executor writes `executions`;
  - the Result Processor writes `evidence`.
- **Agents are pure** (contract in, contract out) and never write. Their tools are read-only.

**Why.** It keeps state changes in the component responsible for them: a job's status is known first by the Executor, and a reservation must be atomic in the Policy Validator. Agents stay testable without a database. Every harness write is idempotent on its key (`deployment_id`, `(proposal_id, attempt)`, `execution_id`), so a repeated Coordinator step is safe.

### D13. RAG

**Choice.** ChromaDB (as in the course) with `gemini-embedding-001`, one collection with metadata filters for target and document type. Akul owns ingestion, the store and the `search_knowledge` tool. The MS2 corpus is QuickPizza's README and API description, k6 documentation excerpts, and runbooks the team writes. Details: [agents.md](agents.md#7-retrieval-rag).

### D14. Metrics

**Choice.** Request metrics come from k6's end-of-test summary: offered and achieved load, latency percentiles and errors. They are always available. Target resource metrics (CPU, memory) come from cAdvisor scraped by Prometheus. They are **optional**, as in the decided workflow: they are enabled in Docker Compose and on GKE, but evidence is still valid without them.

### D15. JSONB plus promoted columns

**Choice (proposed).** Each contract object is stored whole as JSONB (validated by Pydantic on read and write), so contracts can evolve without a migration. Fields the system filters, sorts or plots (status, iteration, latency percentiles, validity) are also stored as typed columns.

### D16. Decided campaign workflow

**Choice.** The team's end-to-end flow ([workflow.md](workflow.md), [PDF](../reference/ATLAS_Complete_Workflow.pdf)) is the source of truth:

- The Request Validator returns `ACCEPTED`, `BLOCKED` (clarify) or `REJECTED` (terminate).
- The planner returns one proposal or `NO_PROPOSAL`.
- The Policy Validator returns `APPROVED`, `REJECTED` (replan) or `DEFERRED` (wait).
- Evidence separates execution status, measurement validity and SLO result.
- The Result Analysis Agent acts as the critic of the plan.
- A deterministic Stop Evaluator decides `CONTINUE` or `STOP` on budget, precision, cancellation and failure.
- A final report covers evidence, estimate, uncertainty and limits.

Two steps the flow leaves implicit were confirmed by the team lead: a **user approval gate** after `ACCEPTED`, and **provisioning** of the service under test before the first planning round.

**Superseded.** An earlier draft of these documents used a critic inside the planner (an ADK `LoopAgent`), planner-requested limit changes, and a `REVISE` policy outcome. All three are removed. A campaign that needs higher limits ends (`NO_PROPOSAL` or `BUDGET_EXHAUSTED`), its report states the limits, and the user starts a new campaign with new limits, which goes through approval again.

