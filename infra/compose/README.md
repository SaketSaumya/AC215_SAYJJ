# Local containers (Docker Compose)

`docker-compose.yml` runs the whole of ATLAS on one machine with one command. Full instructions: [docs/user-manual.md](../../docs/user-manual.md).

```bash
./scripts/start_local.sh                                           # creates/reuses atlas-local, builds and starts → http://localhost:3000
docker compose -f infra/compose/docker-compose.yml ps                # migrate Exited (0), the others running
docker compose -f infra/compose/docker-compose.yml down              # stop (data kept in volumes)
docker compose -f infra/compose/docker-compose.yml down -v           # stop and delete all data
docker compose -f infra/compose/docker-compose.yml up -d postgres mongo   # only the databases (local development)
```

| Service | Image | Port | Role |
|---|---|---|---|
| `frontend` | atlas-frontend:dev | 3000 | React app (nginx); proxies `/api`, `/readyz`, `/healthz` to the coordinator |
| `coordinator` | atlas-coordinator:dev | 9000 | coordinator-service: public API (`/docs`) + workflow runner; calls the two services below over HTTP |
| `agents-service` | atlas-agents:dev | 9100 | Request Understanding, Planning, Provisioning, Result Analysis agents (internal API) |
| `harness-service` | atlas-harness:dev | 9200 | Request + Policy Validators, Provisioning Worker, k6 Executor, Result Processor (internal API); uses the host's Docker Engine through `/var/run/docker.sock` |
| `migrate` | atlas-coordinator:dev | | One-shot: Alembic migrations + seed data, then exits |
| `postgres` | postgres:16.4-alpine | 15432 (host), 5432 (internal) | Campaign state (users, targets, campaigns, events, settings); volume `pgdata` |
| `mongo` | mongo:7.0.14 | 27017 | Evidence store (experiments, planning results, deployments, reports); volume `mongodata` |

Started on demand by the harness, not by this file: one Compose project per service under test (`atlas-<campaign>-target-<deployment>-1`) and one k6 container per run (`atlas-k6-<run>`), both on the `atlas-local` network and removed after each round.

Notes:

- `${PWD}/runtime-artifacts` is mounted into the harness at the same absolute path, because the k6 containers it starts bind-mount their run folder by host path. Runs from the repository root put it in the ignored `runtime-artifacts/` folder.
- `ATLAS_STUB_SERVICES` (empty here) makes the coordinator answer for a service itself: `ATLAS_STUB_SERVICES=agents,harness docker compose ... up -d coordinator` gives fast simulated campaigns with no k6.
- Provisioning uses Gemini by default and requires a key. For explicit offline tests, set `ATLAS_PROVISIONING=template`. Put `GEMINI_API_KEY=...` in `../secrets/atlas.env` (next to the repository folder, never inside it); agents-service reads it if the file exists, checks it with one call at start-up (up to 3 minutes of grace for free-tier rate limits) and uses only free-tier models (`GEMINI_MODEL`, default `gemini-3.1-flash-lite`).
- `postgres-init/` creates the `atlas_test` database for the coordinator's database tests; `mongo-init/` creates the MongoDB users `atlas` (read/write) and `atlas_agent_ro` (read-only). Both run only when the volumes are first created.
- Credentials and agent settings are local development defaults; override them in `infra/compose/.env` (see `.env.example`). ChromaDB and Prometheus are optional extras for later.

`start_local.sh` works from any directory, reads `infra/compose/.env` when present, and initializes the shared external `atlas-local` network. PostgreSQL uses host port 15432 to coexist with other local databases; override `POSTGRES_HOST_PORT` if needed. The four application services keep their existing ports. Run the start script once before using Compose commands directly on a fresh machine.
