# Code Structure

ATLAS is a **modular monolith** ([D1](decisions.md#d1-modular-monolith)). There is one backend package and one image, run as three processes. Components live in separate folders behind typed interfaces, so each owner can work independently.

## 1. Runtime view

```mermaid
flowchart LR
    subgraph Platform["Platform containers (docker compose / GKE)"]
        FE["frontend<br/>Reflex"]
        API["api<br/>FastAPI"]
        CO["coordinator<br/>1..N replicas"]
        SV["supervisor<br/>1 replica"]
        PG[("postgres")]
        CH[("chromadb")]
        PM[("prometheus<br/>optional")]
        CA["cadvisor<br/>optional"]
    end
    subgraph Sandbox["Per-campaign sandbox (created by ATLAS)"]
        SUT["target container<br/>service under test"]
        K6["k6 container<br/>one per execution"]
    end
    VX["Vertex AI<br/>Gemini, embeddings"]
    AS[("Artifact store<br/>local folder / GCS")]

    FE -- "REST" --> API
    API --> PG
    CO --> PG
    SV --> PG
    CO --> CH
    CO --> VX
    CO -- "Docker API / Kubernetes API" --> Sandbox
    SV -- "cancel, teardown" --> Sandbox
    K6 -- "HTTP load" --> SUT
    CA -- "container metrics" --> PM
    CO -- "PromQL" --> PM
    CO --> AS
```

| Process | Command | Replicas | Does | Never does |
|---|---|---|---|---|
| `api` | `docker-entrypoint.sh api` | 1..N | Authenticates users; validates and stores requests, messages, approvals and stop requests; serves reads | Run campaign steps or call agents |
| `coordinator` | `docker-entrypoint.sh coordinator` | 1..N | Claims campaigns and runs one step at a time ([coordinator.md](coordinator.md)) | Act on a campaign it has not leased |
| `supervisor` | `docker-entrypoint.sh supervisor` | 1 | Stops, deadlines, expired leases, orphan cleanup | Plan or launch anything |
| `migrate` | `docker-entrypoint.sh migrate` | job | Runs Alembic migrations, then exits | |
| `ingest` | `docker-entrypoint.sh ingest <path>` | job | Loads documents into ChromaDB | |

## 2. Repository layout

```
AC215_SAYJJ/
├── docker-compose.yml            # full local stack
├── .env.example                  # copy to .env; no secrets in git
├── .pre-commit-config.yaml
├── .github/
│   ├── workflows/ci.yml          # lint, test, coverage, image build
│   ├── pull_request_template.md
│   └── CODEOWNERS
├── corpus/                       # RAG source documents (markdown, OpenAPI), by target
│   ├── common/                   # k6 docs excerpts, team runbooks
│   └── quickpizza/
├── docs/
│   ├── architecture.md
│   ├── datasets.md
│   └── design/                   # these documents, plus each owner's LLD
├── latex/                        # proposal and SOW
└── src/
    ├── api-service/              # the ATLAS backend (one uv project, one image)
    │   ├── pyproject.toml
    │   ├── uv.lock
    │   ├── Dockerfile
    │   ├── docker-shell.sh
    │   ├── docker-entrypoint.sh
    │   ├── alembic.ini
    │   ├── config/
    │   │   └── platform_policy.yaml
    │   ├── atlas/
    │   │   ├── config.py         # Settings (pydantic-settings, env vars)
    │   │   ├── wiring.py         # builds real or stub components from settings
    │   │   ├── contracts/        # shared typed contracts (see contracts.md)
    │   │   ├── api/              # app.py, deps.py (auth, DB session), errors.py: Saumya
    │   │   │   └── routers/      # one router file per owner (see api.md#ownership)
    │   │   ├── coordinator/      # step loop, state machine, steps, stop evaluator, report, supervisor
    │   │   ├── agents/
    │   │   │   ├── runtime.py    # ADK model config, budget callbacks, fake model
    │   │   │   ├── request_understanding/
    │   │   │   ├── planning/
    │   │   │   ├── analysis/
    │   │   │   └── provisioning/
    │   │   ├── tools/            # shared tool layer: knowledge, evidence, computation
    │   │   ├── rag/              # ChromaDB store, embeddings, ingestion
    │   │   ├── harness/
    │   │   │   ├── request_validator/
    │   │   │   ├── policy_validator/
    │   │   │   ├── executor/     # backends: local_docker.py, gke.py; k6/ templates
    │   │   │   ├── result_processor/
    │   │   │   └── provisioning_worker/
    │   │   ├── db/               # SQLAlchemy models, session, repositories, migrations/
    │   │   └── storage/          # artifact store: local folder or GCS
    │   └── tests/
    │       ├── unit/             # mirrors atlas/; no DB, no network, no model
    │       ├── integration/      # Postgres, Docker
    │       ├── e2e/              # whole stack with stubs
    │       └── fixtures/         # sample requests, k6 summaries, Prometheus responses
    ├── frontend/                 # Reflex app (own pyproject and Dockerfile), shared by everyone
    │   └── atlas_ui/
    │       ├── shell/            # layout, navigation, sign-in, health indicator, API client
    │       ├── pages/            # one module per screen (user-interaction.md)
    │       └── components/       # panels owned by each member: clarification/, deployment/,
    │                             # experiments/, analysis/, …
    └── deployment/               # Pulumi (MS4)
```

## 3. Inside a component folder

Every agent and harness component follows the same pattern:

```
harness/policy_validator/
├── __init__.py
├── interface.py      # Protocol: the only thing other code may depend on
├── stub.py           # deterministic placeholder that satisfies the interface
├── validator.py      # the real implementation (owner)
├── README.md         # short; links to the owner's LLD
└── ...               # owner's private modules
```

Agents add `prompts/` (markdown prompt files) and `agent.py` (ADK agent definitions); see [agents.md](agents.md).

Each owner's slice also includes a router file in `atlas/api/routers/` and panels in `src/frontend/atlas_ui/components/<area>/`. Routers read through repositories and never import agents or harness code. Frontend panels call the API only through the shared client in `atlas_ui/shell/`.

The **stub** ships with the scaffolding, so the whole system runs end to end from day one. An owner replaces it by implementing the interface. `wiring.py` chooses which implementation to use:

```bash
# .env: use the real implementation for listed components, stubs for the rest
ATLAS_REAL_COMPONENTS=planning,executor
```

## 4. Import rules

```mermaid
flowchart TB
    contracts["contracts<br/>(Pydantic only)"]
    agents["agents/*"] --> contracts
    agents --> tools
    tools["tools"] --> contracts
    tools --> rag["rag"]
    tools -. "read-only repositories" .-> db
    harness["harness/*"] --> contracts
    harness --> storage["storage"]
    harness -- "execution-state repositories" --> db
    coordinator["coordinator"] --> agents
    coordinator --> harness
    coordinator --> db["db"]
    api["api"] --> db
    api --> contracts
```

1. `contracts` imports nothing from `atlas`.
2. A component imports only `contracts`, shared utilities (`tools`, `storage`, `rag`) and its own folder. It never imports another component; the Coordinator connects them.
3. Agents never write to the database; the Coordinator persists their outputs. Harness components persist their own execution state through repositories passed to them ([D12](decisions.md#d12-who-persists-what)). `tools` uses read-only views and repositories. Only the `api`, `coordinator`, `supervisor` and `ingest` processes hold write access.
4. `api` never imports `agents` or `harness`; it only stores intent and reads results.
5. flake8 cannot enforce these rules, so reviewers check them. CODEOWNERS routes each folder, router file and frontend area to its owner.

## 5. Configuration

All configuration comes from environment variables, read by `atlas/config.py` (pydantic-settings). `.env.example` lists every variable.

| Variable | Example | Used by |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://atlas:atlas@postgres:5432/atlas` | all |
| `AUTH_MODE` | `dev` (later `google`) | api |
| `GOOGLE_APPLICATION_CREDENTIALS` | `/secrets/atlas-dev.json` | agents, rag, storage |
| `GOOGLE_CLOUD_PROJECT` / `GOOGLE_CLOUD_LOCATION` | `ac215-atlas` / `us-central1` | agents, rag |
| `GOOGLE_GENAI_USE_VERTEXAI` | `TRUE` | agents |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | agents (default) |
| `GEMINI_MODEL_PLANNING`, `GEMINI_MODEL_ANALYSIS`, … | | per-agent override |
| `EMBEDDING_MODEL` | `gemini-embedding-001` | rag |
| `CHROMA_HOST` / `CHROMA_PORT` | `chromadb` / `8000` | rag |
| `PROMETHEUS_URL` | `http://prometheus:9090` (empty disables resource metrics) | result processor, `query_metrics` |
| `ARTIFACT_STORE` | `file:///persistent/artifacts` or `gs://atlas-artifacts` | executor, result processor, api |
| `SANDBOX_BACKEND` | `local_docker` (MS3: `gke`) | provisioning worker, executor |
| `K6_IMAGE` | `grafana/k6:<pinned version>` | executor |
| `ATLAS_REAL_COMPONENTS` | `planning,executor` | wiring |
| `PLATFORM_POLICY_PATH` | `config/platform_policy.yaml` | policy, request validator |
| `COORDINATOR_POLL_INTERVAL_S` / `LEASE_SECONDS` | `1` / `60` | coordinator |

Secrets (service account keys) live in `../secrets/` outside the repository and are mounted at `/secrets`, as in the course tutorials. In GKE they come from Secret Manager.
