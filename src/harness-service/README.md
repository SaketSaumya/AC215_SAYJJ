# Harness service

For GKE execution/evidence log queries and Cloud Logging verification, see the [logging guide](../../docs/ms3/logging.md).

**Owner:** Each harness component owner (Remi, Akul, Lareina, Yuanke); service runtime integration by Saumya for MS2.

One container for the rule-enforced side of ATLAS: Request Validator, Policy Validator, Provisioning Worker, Experiment Executor and Result Processor. Internal API on port 9200, called only by the coordinator. In MS2 it drives the host's Docker Engine (mounted `/var/run/docker.sock`): every service under test is a Docker Compose project and every load test a throw-away k6 container, all on the `atlas-local` network. Kubernetes replaces this later.

## What runs

| Route | Component (owner) | Implementation in MS2 |
|---|---|---|
| `POST /internal/v1/request-validation` | Request Validator (Remi), `request_validator` | real |
| `POST /internal/v1/policy/decisions` | Policy Validator (Yuanke) | [Local policy checks](atlas_harness/policy_validator/README.md): validates campaign limits and remaining budget, preserves fixed-rate characterization, and records idempotent approvals for the Executor. Busy generators return `DEFERRED`; the active-run check is not an atomic reservation |
| `POST /internal/v1/provisioning/authorize`, `POST /internal/v1/deployments`, `GET` and `DELETE /internal/v1/deployments/{campaign}/{deployment}` | Provisioning Worker (Akul), `provisioning_worker` | real: checks the generated Compose file, deploys it, waits for the health path (from inside `atlas-local`), removes it |
| `POST /internal/v1/runs` (`Idempotency-Key`), `GET /internal/v1/runs/{id}`, `POST .../cancel` | Experiment Executor (Lareina), `executor` | real: k6 in a container (`grafana/k6:1.0.0`, 1 CPU, 512 MB). Before a run starts, the harness checks that the Policy Validator authorized this `run_id` with this exact experiment and that the deployment is `READY` at this endpoint |
| `POST /internal/v1/evidence` | Result Processor (Yuanke) | [k6 evidence processing](atlas_harness/result_processor/README.md): measurement-phase latency, errors, achieved RPS and HTTP status counts; explicit quality and SLO results, including unknown measurements; artifact validation, caching and gzip retention. The Coordinator persists returned evidence |
| `POST /internal/v1/cleanup/orphans` | Provisioning Worker (Akul) | Reconciles deployments against Coordinator-supplied ownership information and cleans up eligible orphans |

`GET /healthz` is liveness; `GET /readyz` reports the runtime folder, the k6 image and active runs.

## Run it

In Compose (the normal way) it starts with the rest of the stack: [docs/user-manual.md](../../docs/user-manual.md). Two Compose details matter:

- **Run folder at the same path.** k6 containers are started by the host's Docker Engine, which bind-mounts run folders by host path. Compose therefore mounts `${PWD}/runtime-artifacts` at the same absolute path inside the harness (`ATLAS_RUNTIME_DIR`). Runs, deployments and policy decisions are kept there and survive a harness restart.
- **Readiness from inside the network.** `ATLAS_PROBE_MODE=network`: the harness joins `atlas-local` and checks the service's health path by container name. Use `host` when running the harness directly on your machine.

On its own:

```bash
cd src/harness-service
uv sync
ATLAS_PROBE_MODE=host uv run python -m atlas_harness      # http://localhost:9200/readyz (needs Docker for real runs)
uv run pytest tests/unit/test_basic_policy.py tests/unit/test_k6_result_processor.py tests/unit/test_harness_api.py
```

The full harness suite also imports `atlas_agents` for provisioning tests. Use the repository-root test setup with the service dependencies installed, for example `src/harness-service/.venv/bin/python -m pytest tests/contracts src/harness-service/tests -o asyncio_mode=auto` from the repository root.

Settings (`.env.example`, `ATLAS_` prefix): `ATLAS_RUNTIME_DIR`, `ATLAS_K6_IMAGE`, `ATLAS_K6_CPU`, `ATLAS_K6_MEMORY_MB`, `ATLAS_PROBE_MODE`, `ATLAS_READINESS_TIMEOUT_SECONDS` (90), `ATLAS_MAX_CONCURRENT_RUNS` (1), `ATLAS_PREPULL_IMAGES` (pulled in the background at start-up so the first campaign does not wait).

Docker builds use the repository root as context (`src/harness-service/Dockerfile`); the image adds the Docker CLI and the Compose plugin and runs as root to use the socket. Source: `atlas_harness/`. Tests: `tests/unit/` and `tests/integration/`. Do not import another service's source package.
