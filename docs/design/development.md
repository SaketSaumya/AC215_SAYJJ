# Development Guide

How to set up, run, test and contribute. The tooling follows the course tutorials ([D2](decisions.md#d2-course-tooling)) and the four-container layout ([code-structure.md](code-structure.md)).

> **Status:** the repository has the folder scaffold only. The commands below describe the agreed setup; they work once each service has its `pyproject.toml`, Dockerfile and entrypoint and `infra/compose/` and `infra/kind/` are filled in ([code-structure.md §5](code-structure.md#5-remaining-startup-work)).

**Current setup (2026-10-16).** Remi's and Akul's components run from the repository root with `requirements-provisioning.txt` and the root `pytest.ini`/`conftest.py` ([lld/provisioning-local-demo.md](lld/provisioning-local-demo.md)); the coordinator is its own `uv` project in `src/coordinator-service` with `shared/contracts` as an editable path dependency. Both setups work side by side.

## 1. Prerequisites

- Docker Desktop (or Docker Engine) with Compose
- `kind` and `kubectl` for the local Kubernetes cluster (`brew install kind kubectl`)
- `uv` ([install](https://docs.astral.sh/uv/getting-started/installation/)) and Python 3.12
- `gcloud` CLI, access to the team GCP project, and a service-account key for Vertex AI and GCS
- `pre-commit` (installed through uv: `uv tool install pre-commit`)

## 2. First-time setup

```bash
git clone git@github.com:SaketSaumya/AC215_SAYJJ.git
cd AC215_SAYJJ
cp .env.example .env                                  # then fill in GOOGLE_CLOUD_PROJECT and friends
mkdir -p ../secrets && cp <your-key>.json ../secrets/atlas-dev.json   # never inside the repo
pre-commit install
cd src/<your-service> && uv sync                      # one virtual environment per service; shared/ libraries
                                                      # are installed as path dependencies
```

Work in the service that contains your component: `agents-service` for agents, `harness-service` for harness components, `coordinator-service` for the Coordinator and the public API routers, and `frontend` for UI panels. Most members work in two or three of them.

## 3. Running the stack

```bash
sh infra/kind/setup.sh                                # once: kind cluster "atlas", writes ../secrets/kubeconfig,
                                                      # pre-loads the QuickPizza and k6 images
docker compose -f infra/compose/docker-compose.yml up --build
    # postgres, migrate, coordinator-service, agents-service, harness-service, frontend
    # optional profiles: --profile metrics (prometheus), --profile rag (chromadb)
```

Images are built from the repository root, for example `docker build -f src/harness-service/Dockerfile .`, so each image can copy its service plus the `shared/` libraries it needs.

| Container | Port | Reachable from | Holds credentials for |
|---|---|---|---|
| `frontend` | http://localhost:3000 | your browser | none |
| `coordinator-service` | http://localhost:9000 (`/docs` for OpenAPI) | frontend, scripts | PostgreSQL (read-write) |
| `agents-service` | `agents-service:9100` (internal) | coordinator only | Vertex AI; PostgreSQL (read-only role) |
| `harness-service` | `harness-service:9200` (internal) | coordinator only | PostgreSQL (read-write), Kubernetes, GCS |
| Prometheus (optional) | http://localhost:9090 | harness | |
| ChromaDB (optional) | `chromadb:8000` (internal) | agents | |

**Stubs.** Each service starts its components as deterministic stubs, so a campaign can run end to end without Vertex AI or real k6 runs. Each service reads `ATLAS_REAL_COMPONENTS` and switches only its own components to the real implementation:

```bash
ATLAS_REAL_COMPONENTS=planning,executor   # agents-service: planning is real; harness-service: executor is real
```

To work inside a container, as in the course tutorials: `cd src/<service> && sh docker-shell.sh`.

## 4. Tests

```bash
cd src/<service>
uv run pytest tests/unit                  # fast; no database, network or model
uv run pytest tests/integration           # needs `docker compose up postgres`, and kind for harness tests
uv run pytest -m live                     # agents-service only: real Vertex AI calls; never in CI
uv run pytest --cov --cov-report=term-missing
cd ../.. && uv run pytest tests/contracts tests/e2e   # repository-level tests
```

| Test type | Where | What it covers | Owner |
|---|---|---|---|
| Unit | `src/<service>/tests/unit/` | Each component against its contract, using fixtures and `FakeLlm` | Each component owner |
| Contract | `tests/contracts/` | Example JSON for every contract parses; each internal route accepts and returns its contract | Saumya |
| Integration | `src/<service>/tests/integration/` | Persistence and migrations on Postgres; provisioning, k6 Jobs and cleanup against QuickPizza on kind; coordinator clients against running services | DB and clients: Saumya; Kubernetes: Akul and Lareina |
| End to end | `tests/e2e/` | With all four containers on stubs, a campaign reaches `FINISHED`; a stopped campaign reaches `CANCELLED` with no Kubernetes objects left | Saumya |

Coverage targets from the milestones: at least **50 %** of backend code by MS4 and **70 %** by MS5, measured per service. CI fails below the current target.

## 5. Code style

- `black` (line length 120) and `flake8` run on commit through `pre-commit`, as in the course's cheese-app-ci-cd.
- Type hints on all public functions; Pydantic models for all data that crosses a component boundary.
- Prompts are markdown files under `prompts/`, not strings in code.
- Logs: standard `logging`, one line per event, always including `campaign_id`, `experiment_id` and `run_id` where relevant.
- Follow the container and import boundaries in [code-structure.md](code-structure.md#4-container-and-import-boundaries): services talk over HTTP, never by importing each other.

## 6. Git workflow

| Rule | Detail |
|---|---|
| Branches | `<name>/<topic>`, for example `lareina/executor-k6-job` |
| Base | Branch from `main`; rebase or merge `main` before opening the PR |
| PR size | One component or one concern per PR; contract changes in their own PR |
| Reviews | At least one teammate approves; CODEOWNERS adds the owners of the folders you touch. Contract and schema changes need the owners in [contracts.md](contracts.md#14-changing-a-contract) |
| Merging | Squash-merge after CI passes; the author merges after approval |
| Never commit | Secrets, `.env`, service-account keys, `.DS_Store`, large data files |

The PR template asks for: what changed, the contracts touched, how it was tested, and screenshots for UI changes.

## 7. CI (GitHub Actions)

Every PR and every push to `main`:

1. `pre-commit run --all-files` (black, flake8, YAML and JSON checks, private-key detection)
2. Unit tests with coverage for each service that changed, plus the repository contract tests
3. Integration tests against a Postgres service container and a kind cluster (created in the CI job)
4. Docker image builds for `frontend`, `coordinator-service`, `agents-service` and `harness-service`

Deployment (Pulumi, GKE) is added in MS4.

## 8. Definition of done for an MS2 component

1. LLD written ([lld/TEMPLATE.md](lld/TEMPLATE.md)) and linked from the component's `README.md`.
2. The real implementation satisfies the interface; the stub still exists for other developers.
3. Your public API routers ([api.md](api.md#ownership)) and your component's internal route ([api.md](api.md#internal-service-apis-draft)) are implemented with tests, and your frontend panels show your component's data.
4. Unit tests for the main paths and at least one failure path.
5. The end-to-end stub campaign still passes with your component switched to real.
6. Reviewed and merged through a PR.
