# Development Guide

> **Runtime-layout update (2026-10-13):** The team now uses four application containers. See [code-structure.md](code-structure.md) for the actual starter folders and service boundaries. Older `src/api-service` paths, in-process calls and startup commands below are draft material awaiting migration; this scaffold is not runnable yet.

How to set up, run, test and contribute. The tooling follows the course tutorials ([D2](decisions.md#d2-course-tooling)).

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
cp .env.example .env                        # then fill in GOOGLE_CLOUD_PROJECT and friends
mkdir -p ../secrets && cp <your-key>.json ../secrets/atlas-dev.json   # never inside the repo
pre-commit install
cd src/api-service && uv sync               # local virtual environment for tests and your editor
```

## 3. Running the stack

```bash
sh kind/setup.sh                            # once: creates the kind cluster "atlas", writes ../secrets/kubeconfig,
                                            # pre-loads the QuickPizza and k6 images
docker compose up --build                   # postgres, migrate, api, coordinator, supervisor, frontend (+ prometheus, chromadb via profiles)
# optional, only with RAG_ENABLED=true:
docker compose --profile rag up -d chromadb
docker compose run --rm api ingest /corpus  # load the RAG corpus
```

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| API and OpenAPI docs | http://localhost:9000/docs |
| Prometheus | http://localhost:9090 |
| ChromaDB (optional) | http://localhost:8000 |

All components start as **stubs**, so a campaign runs end to end without Vertex AI. Switch your component to the real implementation in `.env`:

```bash
ATLAS_REAL_COMPONENTS=planning,executor
```

To work inside the backend container, as in the course tutorials: `cd src/api-service && sh docker-shell.sh`.

## 4. Tests

```bash
cd src/api-service
uv run pytest tests/unit                       # fast; no database, Docker or model
uv run pytest tests/integration                # needs `docker compose up postgres`, and the kind cluster for provisioning and k6 tests
uv run pytest tests/e2e                        # needs the full stack (stubs)
uv run pytest -m live                          # real Vertex AI calls; never in CI
uv run pytest --cov=atlas --cov-report=term-missing
```

| Test type | Where | What it covers | Owner |
|---|---|---|---|
| Unit | `tests/unit/<mirrors atlas>/` | Each component against its contract, using fixtures and `FakeLlm` | Each component owner |
| Contract | `tests/unit/contracts/` | Example JSON for every contract parses; stubs satisfy their Protocols | Saumya |
| Integration | `tests/integration/` | Repositories and migrations on Postgres; provisioning, readiness, k6 Jobs and cleanup against QuickPizza on kind | DB: Saumya; Kubernetes: Akul and Lareina |
| End to end | `tests/e2e/` | A stub campaign reaches `FINISHED`; a stopped campaign reaches `CANCELLED` with no Kubernetes objects left | Saumya |

Coverage targets from the milestones: at least **50 %** of backend code by MS4 and **70 %** by MS5. CI fails below the current target.

## 5. Code style

- `black` (line length 120) and `flake8` run on commit through `pre-commit`, as in the course's cheese-app-ci-cd.
- Type hints on all public functions; Pydantic models for all data that crosses a component boundary.
- Prompts are markdown files under `prompts/`, not strings in code.
- Logs: standard `logging`, one line per event, always including `campaign_id`, `experiment_id` and `run_id` where relevant.
- Follow the import rules in [code-structure.md](code-structure.md#4-import-rules).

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
2. Backend unit and contract tests with coverage
3. Integration tests against a Postgres service container and a kind cluster (created in the CI job)
4. Docker image builds for `api-service` and `frontend`

Deployment (Pulumi, GKE) is added in MS4.

## 8. Definition of done for an MS2 component

1. LLD written ([lld/TEMPLATE.md](lld/TEMPLATE.md)) and linked from the component's `README.md`.
2. The real implementation satisfies the interface; the stub still exists for other developers.
3. Your API endpoints ([api.md](api.md#ownership)) are implemented with tests, and your frontend panels show your component's data.
4. Unit tests for the main paths and at least one failure path.
5. The end-to-end stub campaign still passes with your component switched to real.
6. Reviewed and merged through a PR.
