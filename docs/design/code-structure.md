# Four-container code structure

Layout requested on 2026-10-13: **one frontend container, one agents container, one harness container and one coordinator container**. This replaces the earlier single-backend-image layout. The component list remains the same; no separate manifest validator is introduced.

This change scaffolds folders, ownership notes and empty Python packages. It does **not** implement service APIs, business logic, Dockerfiles, Compose, dependency environments or a runnable stub campaign. Those are the next implementation tasks.

## 1. Runtime view

```mermaid
flowchart LR
    FE["Frontend · Reflex"] -->|public API| CO["Coordinator · API + workflow"]
    CO -->|internal HTTP / JSON| AG["Agents · all four reasoning agents"]
    CO -->|internal HTTP / JSON| HA["Harness · all five existing components"]
    CO --> DB[(PostgreSQL)]
    HA --> DB
    AG --> VX[Gemini / Vertex AI]
    HA --> K8S["Kubernetes · target service + k6 jobs"]
```

Arrows show service calls; responses return to the coordinator. Planning and provisioning agent calls can run concurrently. Execution starts only after the plan is authorized and the deployment is ready. Agents do not call harness components or other agents across components.

These are **four application containers**, not four containers for the entire environment. PostgreSQL and optional ChromaDB/Prometheus remain supporting infrastructure; target deployments and k6 jobs are separate transient workloads. Public API and workflow responsibilities share the coordinator container, but request handlers should not execute long campaign steps.

## 2. Folder layout

```text
AC215_SAYJJ/
├── src/
│   ├── frontend/                         # one frontend image
│   │   ├── atlas_ui/
│   │   │   ├── shell/                    # navigation, state, API client
│   │   │   ├── pages/
│   │   │   └── components/               # each member's panels
│   │   └── tests/{unit,integration}/
│   ├── agents-service/                   # one image for all agents
│   │   ├── atlas_agents/
│   │   │   ├── api/                      # internal service routes
│   │   │   ├── runtime/                  # ADK/Gemini configuration
│   │   │   ├── request_understanding/    # Jiaqing (Remi)
│   │   │   ├── planning/                 # Lareina (Jiayu)
│   │   │   ├── provisioning/             # Akul
│   │   │   ├── analysis/                 # Yuanke
│   │   │   ├── tools/                    # read-only tools
│   │   │   └── rag/                      # optional; Akul
│   │   └── tests/{unit,integration}/
│   ├── harness-service/                  # one image for all harness parts
│   │   ├── atlas_harness/
│   │   │   ├── api/                      # internal service routes
│   │   │   ├── request_validator/        # Jiaqing (Remi)
│   │   │   ├── policy_validator/         # Yuanke
│   │   │   ├── provisioning_worker/      # Akul
│   │   │   ├── executor/k6/              # Lareina (Jiayu)
│   │   │   ├── result_processor/         # Yuanke
│   │   │   └── kubernetes/               # shared client/naming helpers
│   │   └── tests/{unit,integration}/
│   └── coordinator-service/              # one image; Saumya
│       ├── atlas_coordinator/
│       │   ├── api/routers/              # public API; router ownership by feature
│       │   ├── workflow/                 # state machine, parallel join, stop/report
│       │   └── clients/                  # agents and harness HTTP clients
│       └── tests/{unit,integration}/
├── shared/                               # libraries, NOT containers
│   ├── contracts/atlas_contracts/        # Pydantic I/O; names only for now
│   ├── persistence/atlas_persistence/    # models, repositories, migrations
│   └── storage/atlas_storage/            # local/GCS artifact interfaces
├── infra/
│   ├── compose/                         # local platform orchestration
│   ├── kind/                            # local test cluster, pending runtime decision
│   ├── kubernetes/                      # ATLAS platform deployment manifests
│   └── pulumi/                          # cloud infrastructure
├── tests/{contracts,e2e,fixtures}/
├── corpus/                              # optional RAG documents
├── docs/                                # design, contracts and owner LLDs
└── latex/                               # existing proposal/SOW
```

Each agent folder also has `prompts/`. Empty directories have README files so Git preserves them. Contract modules are docstring-only placeholders, not settled schemas.

## 3. Where each person starts

| Owner | Main implementation folders |
|---|---|
| Akul | `src/agents-service/atlas_agents/provisioning/`, `src/harness-service/atlas_harness/provisioning_worker/`; optional `rag/` |
| Lareina (Jiayu) | `src/agents-service/atlas_agents/planning/`, `src/harness-service/atlas_harness/executor/` |
| Jiaqing (Remi) | `src/agents-service/atlas_agents/request_understanding/`, `src/harness-service/atlas_harness/request_validator/` |
| Yuanke | `src/agents-service/atlas_agents/analysis/`, `src/harness-service/atlas_harness/{policy_validator,result_processor}/` |
| Saumya | `src/coordinator-service/`, shared contracts and database integration |
| Everyone | Feature routers under coordinator `api/routers/`, frontend panels, component tests and LLD |

For each component, add its implementation (`agent.py`, `worker.py` or `validator.py` as appropriate), deterministic helpers, and unit tests. Agent prompts stay in Markdown files. Component owners agree schemas in `shared/contracts/atlas_contracts/` before connecting services. Shared agents/harness API integration ownership needs team confirmation.

## 4. Container and import boundaries

- Each service gets its own `pyproject.toml`, `uv.lock`, `Dockerfile` and entrypoint **when its runtime is implemented**. Do not use one virtual environment for every service.
- Use the repository root as Docker build context, e.g. `docker build -f src/agents-service/Dockerfile .` once that Dockerfile exists. Copy only the relevant service and required shared libraries into each image.
- Services install shared libraries as packages. Do not use cross-service `sys.path` tricks or copy/paste schemas.
- `atlas_contracts` depends on schema/validation libraries only; it must not import a service, database or cloud client.
- The coordinator calls agents/harness through typed HTTP clients, not Python imports. HTTP/JSON is the starter transport convention; operation routes and payload versions still need agreement.
- Only the coordinator public API is exposed to the frontend. Agents and harness APIs stay internal, with service authentication to be implemented before deployment.
- The coordinator persists campaign state and agent outputs; the harness persists operation state. Shared database code does not grant shared write ownership. Read-only agent tools receive restricted credentials.
- Kubernetes credentials stay in the harness service. Gemini credentials stay in the agents service. Artifact access is scoped to the services that need it. Secrets are never committed.
- Put target-generated YAML in the artifact store; `infra/kubernetes/` is for deploying ATLAS itself.

## 5. Remaining startup work

1. Confirm shared schemas and service API routes with the owners. For long operations, agree submit/status/cancel behavior, timeouts and idempotency.
2. Add packaging/lockfiles, service bootstraps and health endpoints, then one Dockerfile per service and the Compose definition under `infra/compose/`.
3. Wire the coordinator clients and persistence, and add explicit stubs for components not yet implemented. No successful stub campaign is claimed by this scaffold.
4. Resolve manifest validation/resource admission ownership (open issues #3/#12) within the existing components. Do not add a sixth harness component by default.
5. Resolve the independent Supervisor requirement under the four-container strategy. It must remain able to stop/clean up work when coordinator execution is unavailable; its runtime placement is not decided by this folder scaffold.

The other design documents were migrated to this layout on 2026-10-14 (paths, internal HTTP calls, per-service setup). This document stays the reference for source locations and service boundaries; workflow and contract details remain drafts until the relevant open issues are decided.
