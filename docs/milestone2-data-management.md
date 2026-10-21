# MS2 data management and versioning

This inventory describes the implemented local system. It supplements the MS2 report and distinguishes current storage from the historical cloud/RAG proposal in [datasets.md](datasets.md).

## Per-service inventory

| Service/container | Data read | Data produced / location | Current version or identity mechanism |
|---|---|---|---|
| Frontend | Coordinator API responses; user description, form values and replies | Sends requests/approvals; renders progress and reports | Git revision + `package-lock.json` version the UI; it is not a dataset store |
| Coordinator | Requests, approved specifications, agent and harness responses | PostgreSQL campaign state/events; MongoDB experiments, plans, deployments and reports; uploaded archives in the shared upload volume | Campaign/session/experiment/run IDs; spec versions; optimistic row versions; ordered events; SQL migrations; upload SHA-256 |
| Agents Service | Campaign/planning/provisioning contexts; read-only evidence history for analysis | Typed proposals and feedback returned to Coordinator | Prompts/code and `uv.lock` versioned in Git; active backend/model configuration must be recorded for a run. Remote model outputs are not guaranteed reproducible |
| Harness Service | Authorized plan, target proposal, input archive, k6 artifacts | Temporary target containers; execution records, generated k6 script, stdout/stderr, summary and raw metrics under `runtime-artifacts/`; evidence returned to Coordinator | Deployment/run IDs, persistent executor registry, archive integrity validation, artifact paths |
| PostgreSQL | Coordinator writes | Campaign state and audit/event records in Compose `pgdata` volume | Alembic migration history under `shared/persistence/atlas_persistence/migrations`; rows retain workflow IDs and versions |
| MongoDB | Coordinator evidence documents | Experiments, planning results, deployments and reports in Compose `mongodata` volume | Documents keyed by workflow identities; history tied to experiments; not a full immutable snapshot/version-control system |
| Migration container | SQL migration files and seed definitions | Initializes/updates PostgreSQL schema and seeds | Versioned Alembic migrations; uses the coordinator image |
| Target and k6 containers | Selected target image and generated workload | HTTP responses, service logs and k6 measurements; containers removed after execution | Workload/image references and deployment/run identity retained. Tag-based image references can change over time |

Current implementation references: [persistence library](../shared/persistence/README.md), [upload API](../src/coordinator-service/atlas_coordinator/api/routers/uploads.py), [image archive contract](../shared/contracts/atlas_contracts/image_archive.py), [k6 runtime](../src/harness-service/atlas_harness/executor/k6/runtime.py), and [Compose configuration](../infra/compose/docker-compose.yml).

## Inputs and datasets

ATLAS generates its primary dataset by running controlled load tests; it does not train a model on a fixed external dataset. Inputs include the target image/archive, endpoint definition, headers/body, resource settings, latency/error targets and budgets. Outputs include time-series samples, execution logs, configuration, derived percentiles, quality checks and reasoning feedback.

Registry image references and uploaded image archives are distinct. Upload handling computes an archive SHA-256 and validates the image structure/configuration. The worker verifies and loads an authorized archive before deployment. A digest identifies bytes; a tag such as `latest` is not an immutable version. Python services use `uv.lock`; the frontend uses `package-lock.json`. These pin application dependencies, not experiment data or the Gemini provider's behavior.

## Evidence retained for the recorded MS2 run

[The recorded run folder](../logs/quickpizza-2026-10-20/README.md) contains:

- Campaign settings, messages, events, planning results, deployment metadata, experiments and reports, separated by campaign ID.
- k6 script, stdout/stderr and summary for each run; Authorization values are redacted in exported text.
- Application-service logs for the capture window and sampled target-container logs (`.log.gz`).
- A container timeline showing observed overlap and start/end timestamps.

Raw per-request metric files remain in ignored `runtime-artifacts/` paths referenced by the evidence; they are not duplicated into the submitted log folder. Exported paths refer to the original machine and do not make those files portable. On a fresh checkout, rerunning the workflow produces new IDs and artifacts. This is a documented limitation, not a claim that all raw data is checked into Git.

The runtime has no implemented GCS uploader or RAG ingestion/vector store. `shared/storage` and the RAG directories describe planned extensions. Do not infer those capabilities from historical diagrams.

## Reproduction limits

- Preserve the final code commit, workload/spec, active agent modes, image identity and resource settings when comparing runs.
- Local campaigns share the host and Docker resources; timing, scheduling and concurrent work affect results. A single run does not measure run-to-run uncertainty.
- `PARTIAL`/`INVALID` measurements cannot establish a passing capacity or a failing-rate upper bound. Execution completion, evidence quality and SLO outcome are separate.
- Named volumes retain data across container restarts; they are not a backup. No complete database dump, DVC pipeline or immutable dataset release is claimed here.
- Private API keys remain outside the repository. Screenshots showing the QuickPizza public demo token are distinct from private Gemini credentials.
