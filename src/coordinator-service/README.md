# coordinator-service

For GKE log queries, workflow-error troubleshooting and Cloud Logging evidence, see the [logging guide](../../docs/ms3/logging.md).

**Owner:** Saumya. Public router files belong to their component owners ([api.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/api.md#ownership)).

One container with two parts:

- **Public API** (FastAPI) for the frontend and scripts. Request handlers only record intent and serve reads.
- **Workflow runtime**: a background loop that owns every campaign transition. It runs planning (branch A) and provisioning (branch B) in parallel each round, joins them, runs the experiment, cleans up, processes, analyzes and decides to stop or continue ([coordinator.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/coordinator.md), [workflow.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/workflow.md)).

It talks to `agents-service` and `harness-service` over internal HTTP; in Docker Compose both are real containers. For development and tests, **built-in stubs** (`ATLAS_STUB_SERVICES=agents,harness`, the default outside Compose) answer for them with the same contracts and a simulated service whose capacity is 320 requests per second, so whole campaigns run in seconds without Docker.

## Run it

The whole stack (PostgreSQL, MongoDB, agents-service, harness-service, coordinator, frontend) starts with Docker Compose: see [docs/user-manual.md](../../docs/user-manual.md). For coordinator development:

```bash
cd src/coordinator-service
uv sync                                   # Python 3.12 venv with dev tools and shared/{contracts,persistence} (editable)
uv run python -m atlas_coordinator        # http://localhost:9000/docs ; in-memory storage, agents and harness stubbed

# with the databases (start them with: docker compose -f infra/compose/docker-compose.yml up -d postgres mongo)
uv run python -m atlas_persistence.migrate
ATLAS_STORE=database uv run python -m atlas_coordinator

uv run pytest                             # unit + integration tests on the in-memory stores
ATLAS_TEST_POSTGRES_URL=postgresql+asyncpg://atlas:atlas@localhost:5432/atlas_test \
ATLAS_TEST_MONGO_URL='mongodb://root:atlas-root@localhost:27017/?authSource=admin' \
  uv run pytest                           # ... and again on PostgreSQL + MongoDB
sh docker-shell.sh                        # a shell in the container (build context: repository root)
```

## Storage

`ATLAS_STORE=memory` (default) keeps everything in the process. `ATLAS_STORE=database` uses:

| Store | Code | Holds |
|---|---|---|
| PostgreSQL (`ATLAS_POSTGRES_URL`) | `store/postgres.py`, tables in `shared/persistence/atlas_persistence/schema.py` | campaigns (columns for claiming and lists + the full record as JSONB), events, users, targets, settings |
| MongoDB (`ATLAS_MONGO_URL`) | `store/mongo.py`, projection in `store/projection.py` | evidence store: experiments, planning results, deployments, reports |

After every saved step the runner mirrors the campaign into MongoDB. Before each planning call the engine reads the campaign's history from it and sends it as `PlanningContext.history`; `GET /api/v1/campaigns/{id}/history` shows that same list.

Try a campaign with the stubs:

```bash
curl -s -X POST localhost:9000/api/v1/campaigns -H 'content-type: application/json' \
  -d '{"intent": "Find the capacity of ghcr.io/grafana/quickpizza-local:latest"}'          # -> id, phase
curl -s localhost:9000/api/v1/campaigns/<id>                                                # AWAITING_APPROVAL
curl -s -X POST localhost:9000/api/v1/campaigns/<id>/approve -H 'content-type: application/json' \
  -d '{"spec_version": 1}'
curl -s localhost:9000/api/v1/campaigns/<id>/events                                         # live timeline
curl -s localhost:9000/api/v1/campaigns/<id>/report                                         # once FINISHED
```

## How it uses the teammates' components

| Step | Component (owner) | Contract | Coordinator behavior |
|---|---|---|---|
| Understanding | Request Understanding Agent (Remi) | `CampaignRequest` → `RequestUnderstandingResult` (`atlas_contracts.request`) | One `session_id` per conversation, a new `request_id` per round; saves the `RequestDraft` between rounds (`INCOMPLETE`) |
| Validation | Request Validator (Remi) | `validate(request_id, user_id, specs, total_budget_usd)` → `CampaignValidationResult` | `BLOCKED`: issues become questions and a `RequestDraft` is rebuilt from the user's values, so the fix goes back through the agent. `REJECTED`: the campaign ends |
| Several campaigns | — | `specs` is a list sharing one target and one total budget | The user approves the request once. This campaign runs `specs[0]`; one linked campaign is created per other spec (`related_campaign_ids`, same `session_id`) |
| Planning (branch A) | Planning Agent (Lareina) | `PlanningContext(campaign_id, campaign_spec, iteration, remaining_budget, history)` → `PlanningResult` = `ProposeResult` \| `StopResult` \| `PlanningFailedResult` (`atlas_contracts.planning`, `atlas_contracts.experiment`) | `history`: the campaign's earlier experiments (`ExperimentSummary`: proposal, policy rejection, measured rates and latencies, SLO results, analysis findings), read from the MongoDB evidence store. Remaining budget converted to whole experiments and seconds; idempotency key `campaign_id:iteration`. PROPOSE becomes an experiment for the Policy Validator, STOP goes to the stop rules, FAILED counts as a replan. A reply that does not match the contract fails the step (no lenient pass-through for agreed unions) |
| Provisioning (branch B) | Provisioning Agent and Worker (Akul) | `ProvisioningContext` → `ProvisioningResult` → `authorize` → `AuthorizedProvisioning` → `deploy` / `get_status` / `cleanup` → `ProvisioningWorkerResult` (`atlas_contracts.provisioning`) | Docker Compose; CPU and memory from `ServiceResources` (`ATLAS_SERVICE_CPU`, `ATLAS_SERVICE_MEMORY_MB`); a fresh `deployment_id` on every retry; cleanup after every experiment. MS2 provisions every service under test: non-`docker_image` targets end the campaign with a clear error |
| Execution | Executor (Lareina) | `submit(ExecutionInput)` → `ExecutionHandle`; `get_record(run_id)` → `ExecutionRecord`; `cancel(run_id, reason)` → `CancellationReceipt` (`atlas_contracts.execution`) | `ExecutionInput` carries the policy-approved `ExperimentSpec` and the round's READY `ProvisioningWorkerResult`; polled until a terminal status; the record (minus the echoed request) is kept as the run result |
| Budget | — | `max_experiments`, `max_total_runtime_sec`, `max_cost_usd`; `COST_PER_SECOND_USD` | Charged per experiment (warm-up + measurement); the stop rules end the campaign when any line runs out |

Policy, evidence and analysis still use the coordinator's draft messages.

## Changing requests and replies on the fly

| To change… | Edit |
|---|---|
| An **agreed** message (request, validation, provisioning) | `shared/contracts/atlas_contracts/` together with its owner; the coordinator imports these models directly |
| An agreed message for planning or execution | `shared/contracts/atlas_contracts/{planning,experiment,execution}.py` with Lareina |
| A **draft** message (policy, evidence, analysis) | `atlas_coordinator/messages.py`. Drafts are lenient: extra fields are accepted and kept, most fields are optional |
| **Where and how** a message is sent: route, method, timeout, retries, idempotency key | `atlas_coordinator/operations.py`, one row per operation |
| What a **stub** answers | `atlas_coordinator/clients/stubs.py`, one method per operation (`_<operation>`); agreed replies are built with the shared models |
| What the coordinator **puts into** a request | `workflow/engine.py` (`_planning_context`, `_provisioning_context`, the run's `ExecutionInput`) and `workflow/views.py` (policy) |
| What the **public API replies** to the frontend | `atlas_coordinator/api/views.py` (and `api/schemas.py` to document it in OpenAPI) |
| How a reply **moves the workflow** | `atlas_coordinator/workflow/engine.py`, one handler per phase |

Settings (`.env.example`): `ATLAS_STUB_SERVICES` chooses which services are stubbed (`agents,harness`, `agents`, `harness` or empty; Compose sets it empty). With a service unstubbed, `ATLAS_AGENTS_URL` / `ATLAS_HARNESS_URL` say where it is (`http://localhost:9100` / `:9200` when the coordinator runs on your machine and the services in Compose). `ATLAS_STRICT_CONTRACTS=true` makes draft replies that do not match fail loudly instead of passing through.

## Layout

```
atlas_coordinator/
├── config.py           settings (ATLAS_* environment variables)
├── messages.py         agreed contracts (imported from shared/contracts) + DRAFT models for the rest
├── operations.py       catalog of internal calls (service, route, timeout, retries, idempotency)
├── clients/            gateway (HTTP or stub per service), HTTP client with retries, stubs
├── workflow/           phases, CampaignRecord, engine, commands, stop rules, estimate, report, runner
├── store/              Store + DocumentStore interfaces; memory, PostgreSQL and MongoDB implementations; projection
└── api/                FastAPI app, dependencies, errors, schemas, views, routers/ (one file per owner)
```

## Not done yet

- **Remaining drafts:** policy, evidence and analysis messages move to `shared/contracts` as their owners publish them.
- **Service changes between rounds:** not in `ExperimentSpec` yet; every round deploys the approved service size.
- **HTTP bootstraps:** Remi's, Akul's and Lareina's components expose Python methods; the internal HTTP routes in `operations.py` are the coordinator's proposal for those service wrappers.
- **Supervisor:** placement is still open ([open issue 29](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/open-issues.md#29-four-container-runtime-integration-2026-10-13)). Stop requests already work through the workflow runner.
- **Authentication:** `ATLAS_AUTH_MODE=dev` (the default) keeps development sign-in (`X-Dev-User` / `X-Dev-Role` headers simulate other users). `ATLAS_AUTH_MODE=google` verifies Google ID tokens and keeps server-side sessions (`atlas_coordinator/auth/`); the frontend reads the mode from `GET /api/v1/auth/config` and shows the matching sign-in.
- **Platform policy and token budgets:** the Policy Validator and agents-service will enforce them; the coordinator only sends the allowance and records usage.
