# coordinator-service

**Owner:** Saumya. Public router files belong to their component owners ([api.md](../../docs/design/api.md#ownership)).

One container with two parts:

- **Public API** (FastAPI) for the frontend and scripts. Request handlers only record intent and serve reads.
- **Workflow runtime**: a background loop that owns every campaign transition. It runs planning (branch A) and provisioning (branch B) in parallel each round, joins them, runs the experiment, cleans up, processes, analyzes and decides to stop or continue ([coordinator.md](../../docs/design/coordinator.md), [workflow.md](../../docs/design/workflow.md)).

It talks to `agents-service` and `harness-service` over internal HTTP. Until those exist, **built-in stubs** answer for them, so whole campaigns already run end to end.

## Run it

```bash
cd src/coordinator-service
uv sync                                   # Python 3.12 venv with dev tools and shared/contracts (editable)
uv run python -m atlas_coordinator        # http://localhost:9000/docs ; agents and harness stubbed
uv run pytest                             # unit + integration tests (stubs, no network)
sh docker-shell.sh                        # same, in the container (build context: repository root)
```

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
| Provisioning (branch B) | Provisioning Agent and Worker (Akul) | `ProvisioningContext` → `ProvisioningResult` → `authorize` → `AuthorizedProvisioning` → `deploy` / `get_status` / `cleanup` → `ProvisioningWorkerResult` (`atlas_contracts.provisioning`) | Docker Compose; CPU and memory from `ServiceResources` (`ATLAS_SERVICE_CPU`, `ATLAS_SERVICE_MEMORY_MB`); a fresh `deployment_id` on every retry; cleanup after every experiment. `endpoint` targets skip provisioning |
| Budget | — | `max_experiments`, `max_total_runtime_sec`, `max_cost_usd`; `COST_PER_SECOND_USD` | Charged per experiment; the stop rules end the campaign when any line runs out |

The other components (planning, policy, runs, evidence, analysis) still use the coordinator's draft messages.

## Changing requests and replies on the fly

| To change… | Edit |
|---|---|
| An **agreed** message (request, validation, provisioning) | `shared/contracts/atlas_contracts/` together with its owner; the coordinator imports these models directly |
| A **draft** message (planning, policy, runs, evidence, analysis) | `atlas_coordinator/messages.py`. Drafts are lenient: extra fields are accepted and kept, most fields are optional |
| **Where and how** a message is sent: route, method, timeout, retries, idempotency key | `atlas_coordinator/operations.py`, one row per operation |
| What a **stub** answers | `atlas_coordinator/clients/stubs.py`, one method per operation (`_<operation>`); agreed replies are built with the shared models |
| What the coordinator **puts into** a request | `atlas_coordinator/workflow/views.py` (planning) and `workflow/engine.py` (request, provisioning) |
| What the **public API replies** to the frontend | `atlas_coordinator/api/views.py` (and `api/schemas.py` to document it in OpenAPI) |
| How a reply **moves the workflow** | `atlas_coordinator/workflow/engine.py`, one handler per phase |

Settings (`.env.example`): `ATLAS_STUB_SERVICES` chooses which services are stubbed (`agents,harness`, `agents`, `harness` or empty). `ATLAS_STRICT_CONTRACTS=true` makes draft replies that do not match fail loudly instead of passing through.

## Layout

```
atlas_coordinator/
├── config.py           settings (ATLAS_* environment variables)
├── messages.py         agreed contracts (imported from shared/contracts) + DRAFT models for the rest
├── operations.py       catalog of internal calls (service, route, timeout, retries, idempotency)
├── clients/            gateway (HTTP or stub per service), HTTP client with retries, stubs
├── workflow/           phases, CampaignRecord, engine, commands, stop rules, estimate, report, runner
├── store/              Store interface + in-memory store (Postgres store via shared/persistence: next)
└── api/                FastAPI app, dependencies, errors, schemas, views, routers/ (one file per owner)
```

## Not done yet

- **Persistence:** campaigns live in memory and are lost on restart. A Postgres store implementing `store/base.py` (shared/persistence, docs/design/database.md) is next.
- **Remaining drafts:** planning, policy, runs, evidence and analysis messages move to `shared/contracts` as their owners publish them.
- **HTTP bootstraps:** Remi's and Akul's components expose Python methods; the internal HTTP routes in `operations.py` are the coordinator's proposal for those service wrappers.
- **Supervisor:** placement is still open ([open issue 29](../../docs/design/open-issues.md#29-four-container-runtime-integration-2026-10-13)). Stop requests already work through the workflow runner.
- **Authentication:** development sign-in only (`X-Dev-User` / `X-Dev-Role` headers simulate other users).
- **Platform policy and token budgets:** the Policy Validator and agents-service will enforce them; the coordinator only sends the allowance and records usage.
