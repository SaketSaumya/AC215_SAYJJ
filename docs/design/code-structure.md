# Code Structure

ATLAS is a **modular monolith** ([D1](decisions.md#d1-modular-monolith)). There is one backend package and one image, run as three processes. Components live in separate folders behind typed interfaces, so each owner can work independently.

## 1. Runtime view

```mermaid
flowchart LR
    subgraph Platform["Platform containers (docker compose locally, GKE in the cloud)"]
        FE["frontend<br/>Reflex"]
        API["api<br/>FastAPI"]
        CO["coordinator<br/>1..N replicas"]
        SV["supervisor<br/>1 replica"]
        PG[("postgres")]
        CH[("chromadb<br/>optional")]
        PM[("prometheus<br/>optional")]
    end
    subgraph K8S["Kubernetes: kind locally, GKE in the cloud"]
        subgraph NS["namespace per campaign"]
            SUT["Deployment + Service<br/>service under test, per run"]
            K6["k6 Job<br/>per run"]
        end
    end
    VX["Vertex AI<br/>Gemini, embeddings"]
    AS[("GCS<br/>local folder in dev")]

    FE -- "REST" --> API
    API --> PG
    CO --> PG
    SV --> PG
    CO --> CH
    CO --> VX
    CO -- "Kubernetes API" --> NS
    SV -- "cancel, cleanup" --> NS
    K6 -- "HTTP load" --> SUT
    NS -. "kubelet cAdvisor" .-> PM
    CO -- "PromQL" --> PM
    CO --> AS
```

| Process | Command | Replicas | Does | Never does |
|---|---|---|---|---|
| `api` | `docker-entrypoint.sh api` | 1..N | Authenticates users; validates and stores requests, messages, approvals and stop requests; serves reads | Run campaign steps or call agents |
| `coordinator` | `docker-entrypoint.sh coordinator` | 1..N | Claims campaigns and runs one step at a time ([coordinator.md](coordinator.md)) | Act on a campaign it has not leased |
| `supervisor` | `docker-entrypoint.sh supervisor` | 1 | Stops, deadlines, expired leases and reservations, cleanup of orphaned Kubernetes objects | Plan or launch anything |
| `migrate` | `docker-entrypoint.sh migrate` | job | Runs Alembic migrations, then exits | |
| `ingest` | `docker-entrypoint.sh ingest <path>` | job | Loads documents into ChromaDB (only when RAG is enabled) | |

## 2. Repository layout

```
AC215_SAYJJ/
├── docker-compose.yml            # platform services for local development
├── kind/                         # local Kubernetes cluster config (kind-config.yaml) and setup script
├── .env.example                  # copy to .env; no secrets in git
├── .pre-commit-config.yaml
├── .github/
│   ├── workflows/ci.yml          # lint, test, coverage, image build
│   ├── pull_request_template.md
│   └── CODEOWNERS
├── corpus/                       # RAG source documents (optional), by target
│   ├── common/                   # k6 docs excerpts, team runbooks
│   └── quickpizza/
├── docs/
│   ├── architecture.md
│   ├── datasets.md
│   ├── design/                   # these documents, plus each owner's LLD in design/lld/
│   └── reference/                # team workflow PDF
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
    │   │   ├── coordinator/      # step loop, phases, parallel rounds (join), stop evaluator, report, supervisor
    │   │   ├── agents/
    │   │   │   ├── runtime.py    # ADK model config, budget callbacks, fake model
    │   │   │   ├── request_understanding/   # Jiaqing (Remi)
    │   │   │   ├── planning/                # Lareina (Jiayu): planner, critic, reviser
    │   │   │   ├── provisioning/            # Akul: manifest generation
    │   │   │   └── analysis/                # Yuanke
    │   │   ├── tools/            # shared tool layer: knowledge, evidence, computation, infrastructure (read-only)
    │   │   ├── rag/              # optional: ChromaDB store, embeddings, ingestion
    │   │   ├── harness/
    │   │   │   ├── request_validator/       # Jiaqing (Remi): schema, scope, authorization
    │   │   │   ├── policy_validator/        # Yuanke: decisions, reservations, AuthorizedPlan
    │   │   │   ├── manifest_validation/     # owner TBD (proposed Yuanke), with Akul's manifest checks
    │   │   │   ├── provisioning_worker/     # Akul: apply, readiness, cleanup
    │   │   │   ├── executor/                # Lareina (Jiayu): k6 Jobs; k6/ script templates
    │   │   │   ├── result_processor/        # Yuanke
    │   │   │   └── k8s/                     # shared Kubernetes client wrapper, naming, labels
    │   │   ├── db/               # SQLAlchemy models, session, repositories, migrations/
    │   │   └── storage/          # artifact store: local folder or GCS
    │   └── tests/
    │       ├── unit/             # mirrors atlas/; no DB, no network, no model
    │       ├── integration/      # Postgres; Kubernetes on kind (provisioning, executor)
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
| `RAG_ENABLED` | `false` (default) | tools, rag |
| `CHROMA_HOST` / `CHROMA_PORT` | `chromadb` / `8000` | rag (when enabled) |
| `PROMETHEUS_URL` | `http://prometheus:9090` (empty disables resource metrics) | result processor |
| `ARTIFACT_STORE` | `file:///persistent/artifacts` or `gs://atlas-artifacts` | executor, result processor, api |
| `KUBECONFIG` / `KUBE_CONTEXT` | `/secrets/kubeconfig` / `kind-atlas` (cloud: the GKE context, or in-cluster) | provisioning worker, executor, supervisor |
| `K6_IMAGE` | `grafana/k6:<pinned version>` | executor |
| `ATLAS_REAL_COMPONENTS` | `planning,executor` | wiring |
| `PLATFORM_POLICY_PATH` | `config/platform_policy.yaml` | policy, request validator |
| `COORDINATOR_POLL_INTERVAL_S` / `LEASE_SECONDS` | `1` / `60` | coordinator |

Secrets (service account keys) live in `../secrets/` outside the repository and are mounted at `/secrets`, as in the course tutorials. In GKE they come from Secret Manager.
