# ATLAS user manual

For the current MS4 no-key setup and step-by-step user-flow example, use the [local walkthrough](ms4/local-walkthrough.md). The [MS4 report](../MS4README.md) links application design and test evidence. The detailed guide below originated in MS2.

How to run ATLAS on one machine as it stands today, what each service and container does, and how to check that everything works. Last updated 2026-10-18.

**Contents**

1. [What you are running](#1-what-you-are-running)
2. [Services and containers](#2-services-and-containers)
3. [Prerequisites](#3-prerequisites)
4. [Quick start: everything in Docker](#4-quick-start-everything-in-docker)
5. [Using the app](#5-using-the-app)
6. [Using the API directly](#6-using-the-api-directly)
7. [Where the data lives](#7-where-the-data-lives)
8. [Development modes](#8-development-modes)
9. [Configuration](#9-configuration)
10. [Running the checks](#10-running-the-checks)
11. [Troubleshooting](#11-troubleshooting)
12. [What is real and what is a placeholder](#12-what-is-real-and-what-is-a-placeholder)

---

## 1. What you are running

ATLAS takes a question about an HTTP service ("how many requests per second can this image handle with p95 under 300 ms?"), turns it into a validated test plan, and, once you approve it, runs a loop of load-test experiments until it can answer. Each round it:

1. plans an experiment (Planning Agent) and gets it authorized (Policy Validator), while in parallel it deploys a fresh copy of the service (Provisioning Agent and Worker);
2. runs the k6 load test against it (Executor);
3. removes the deployment, turns the raw k6 results into evidence (Result Processor) and interprets them (Result Analysis Agent);
4. decides whether it knows enough (Stop Evaluator); if not, the next round's planner sees everything learned so far.

At the end it writes a report with the capacity estimate and its uncertainty.

In Milestone 2 **everything runs in containers from one Compose file**: the frontend, the coordinator, agents-service, harness-service and the two databases. The harness deploys the service under test as its own Docker Compose project and runs k6 in a throw-away container, through the host's Docker Engine. A round takes about 25 to 30 seconds (5 s warm-up, 20 s measurement, deploy and clean-up), so a capacity search on the sample service takes 3 to 4 minutes. Provisioning uses Gemini by default and requires a key. Explicit offline testing can select `ATLAS_PROVISIONING=template`; there is no automatic provisioning fallback.

## 2. Services and containers

```mermaid
flowchart LR
  B["Browser<br/>localhost:3000"] --> FE

  subgraph COMPOSE["docker compose (project: atlas)"]
    FE["frontend<br/>nginx + React build<br/>:3000"] -->|"/api, /readyz"| CO
    CO["coordinator<br/>FastAPI API + workflow runner<br/>:9000"]
    CO -->|"internal HTTP"| AG["agents-service<br/>4 agents<br/>:9100"]
    CO -->|"internal HTTP"| HA["harness-service<br/>validators, worker,<br/>executor, processor<br/>:9200"]
    MI["migrate<br/>one-shot Alembic"] --> PG
    CO -->|"campaign state, events"| PG[("postgres<br/>:5432")]
    CO -->|"evidence documents, history"| MG[("mongo<br/>:27017")]
  end

  HA -->|"/var/run/docker.sock"| DE["host Docker Engine"]
  subgraph NET["network atlas-local (created on demand, removed every round)"]
    T["service under test<br/>atlas-&lt;campaign&gt;-target-&lt;deployment&gt;-1"]
    K["k6 load generator<br/>atlas-k6-&lt;run&gt;"]
    K -->|"HTTP load"| T
  end
  DE --> T
  DE --> K
  HA -. "readiness check" .-> T
  AI["Gemini (default provisioning)"] -.-> AG
```

| Container | Image | Port | What it does | Owner |
|---|---|---|---|---|
| `frontend` | `atlas-frontend:dev`, built from `src/frontend` (node build, served by nginx 1.27) | 3000 | The React app from the team's Figma design. nginx serves the built files and proxies `/api`, `/readyz` and `/healthz` to the coordinator, so the browser only talks to this container. | everyone (panels per owner) |
| `coordinator` | `atlas-coordinator:dev`, built from `src/coordinator-service` (python 3.12, uv) | 9000 | **coordinator-service.** The public REST API (`/api/v1/...`, interactive docs at `/docs`) and the background **workflow runner** that moves every campaign through its phases. It is the only component that calls the agents and the harness, and the only writer of both databases. | Saumya |
| `agents-service` | `atlas-agents:dev`, built from `src/agents-service` | 9100 | The four reasoning agents behind an internal API: Request Understanding, Experiment Planning, Provisioning (writes the Compose file for the service under test), Result Analysis. No Docker access, no database writes. Provisioning uses Gemini by default; the other agents have separately configured backends. | Remi, Lareina, Akul, Yuanke |
| `harness-service` | `atlas-harness:dev`, built from `src/harness-service` (adds the Docker CLI and Compose plugin) | 9200 | The rule-enforced side: Request Validator, Policy Validator, Provisioning Worker (deploys and removes the service under test), Experiment Executor (k6) and Result Processor. It reaches the host's Docker Engine through the mounted `/var/run/docker.sock` and keeps its run state in `runtime-artifacts/`. | Remi, Akul, Lareina, Yuanke |
| `migrate` | same image as the coordinator | | One-shot job: applies the PostgreSQL schema (Alembic) and the seed data, then exits. The coordinator starts only after it succeeds. | Saumya |
| `postgres` | `postgres:16.4-alpine` | 15432 host / 5432 internal | **Campaign state.** Users, sessions, platform settings (the kill switch), targets, campaigns and the event log. Transactional: the coordinator claims campaigns with row locks and leases. Volume `pgdata`. | Saumya |
| `mongo` | `mongo:7.0.14` | 27017 | **Evidence store.** One document per experiment (proposal, policy decisions, runs, evidence, analysis feedback), planning results, deployments and final reports. The planner's history is read from here. Volume `mongodata`. | Saumya |

Containers the harness starts and removes on its own, every round, on the `atlas-local` network:

| Container | Image | Lifetime |
|---|---|---|
| Service under test, `atlas-<campaign>-target-<deployment>-1` | the image you test (sample: `ghcr.io/grafana/quickpizza-local:latest`, 0.5 CPU, 256 MB) | deployed when the round starts, removed after the run |
| Load generator, `atlas-k6-<run>` | `grafana/k6:1.0.0` (1 CPU, 512 MB) | one k6 run, then removed; its metrics stay in `runtime-artifacts/` |

Shared libraries (installed into the images, not containers): `shared/contracts` (service message types) and `shared/persistence` (database schema, migrations, evidence-store layout and history reader). Artifact upload/download lives in the Harness Kubernetes executor and Result Processor retrieval code; see [artifact storage](../infra/kubernetes/artifacts/README.md).

### How a campaign moves through the containers

```mermaid
sequenceDiagram
  participant U as Browser
  participant F as frontend (nginx)
  participant C as coordinator
  participant A as agents-service
  participant H as harness-service
  participant D as Docker Engine
  participant P as postgres
  participant M as mongo
  U->>F: New Test, Ask ATLAS
  F->>C: POST /api/v1/campaigns
  C->>P: insert campaign + event
  Note over C: runner claims it (FOR UPDATE SKIP LOCKED + lease)
  C->>A: request-understanding
  C->>H: request-validation
  C->>P: save record, events
  U->>F: Run Test with This Plan
  F->>C: POST /approve
  loop every round
    C->>M: read history (earlier experiments)
    par branch A
      C->>A: planning (with history)
      C->>H: policy decision
    and branch B
      C->>A: provisioning (Compose file)
      C->>H: authorize + deploy
      H->>D: docker compose up, wait for health
    end
    C->>H: start run (authorized run_id, READY deployment)
    H->>D: k6 container
    C->>H: poll run until it ends
    C->>H: delete deployment, process evidence
    C->>A: analysis
    C->>P: save record + events after each step
    C->>M: upsert experiment, planning, deployment documents
    C->>C: Stop Evaluator: continue or stop
  end
  C->>P: final status
  C->>M: report document
  U->>F: polls /events, /report, /history
```

## 3. Prerequisites

| For | You need |
|---|---|
| Running everything (section 4) | Docker Desktop 4.x (or Docker Engine with the Compose plugin) with about 4 GB of memory and 6 GB of free disk for images. On first start Docker Desktop may ask for your Mac password to set up port mapping. Free ports 3000, 9000, 9100, 9200, 15432 and 27017. Internet access on first start, to pull the base images, QuickPizza and k6. |
| Development (section 8) | Also: [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you), Node.js 22 or newer with npm. |
| Default Gemini provisioning | A Gemini API key in `../secrets/atlas.env` (a `secrets` folder next to the repository folder, never inside it), as `GEMINI_API_KEY=...`. ATLAS uses only free-tier models (default `gemini-3.1-flash-lite`); free-tier prompts may be used by Google to improve its products, so describe services accordingly. Provisioning requires this key; `ATLAS_PROVISIONING=template` is an explicit offline alternative. |

## 4. Quick start: everything in Docker

From the **repository root**:

```bash
./scripts/start_local.sh
```

The first build takes a few minutes. Compose starts `postgres` and `mongo`, waits until they are healthy, runs `migrate`, starts `agents-service` and `harness-service`, then `coordinator` and, when it reports ready, `frontend`. The harness pulls the QuickPizza and k6 images in the background as soon as it starts. Check the state:

```bash
docker compose -f infra/compose/docker-compose.yml ps -a
```

`migrate` should show `Exited (0)`, the other six `running (healthy)` or `running`. Then check that nothing is stubbed:

```bash
curl -s localhost:3000/readyz      # {"status":"ready","stubbed_services":[],"workflow":true}
curl -s localhost:9100/readyz      # which implementation each agent uses (gemini or rules)
```

With a key in `../secrets/atlas.env`, the second command shows `"request_understanding":"gemini"` and the model in use; Request Understanding may fall back to `rules` if its check fails. Provisioning stays on Gemini and reports generation failures; a missing key prevents agents-service startup unless template mode is explicitly selected.

Open **http://localhost:3000**, keep the email `dev@atlas.local` (any password; it is not checked in MS2) and press **Continue**. Then run a first test:

1. **Services → Test** on the QuickPizza row (or **New Test**).
2. **Source:** Container Image. Click **QuickPizza · approved** to fill the image, tag and port. **Continue →**.
3. **Describe:** choose **I'll set the targets**, click the **Pizza recommendation · POST /api/pizza** preset (it fills the method, path, JSON body and QuickPizza's demo token; **Home page · GET /** is the other preset) and keep p95 300 ms and errors 1%. Request headers and a JSON body can also be typed by hand for any service. Or choose **Let ATLAS decide** and describe it in your own words, for example *"Find the capacity of GET / with p95 under 300 ms and errors under 1%"*. **Ask ATLAS →**. The agent panel on the right shows the request being understood and validated. If something is missing (without Gemini the agent only uses what you state), the agent asks in the panel; answer there, for example *"GET /, p95 under 300 ms"*.
4. **Test Plan:** every value with where it came from (YOU, AGENT, DEFAULT) and a **why** explanation. **Accept all** (or edit values and **Re-validate with my edits**).
5. **Review:** **Run Test with This Plan**.
6. **Live Run** shows each round: planning and sandbox progress (you can watch `docker ps` show the QuickPizza and k6 containers come and go), the measured request rate, p95 latency and error rate, the capacity interval narrowing, and the event log. Each round takes about half a minute.
7. **View results:** the verdict, latency vs load, the diagnosis and recommendations. The **History** tab shows the planner's history, read from MongoDB.

What to expect on the sample service (measured on a MacBook with Docker Desktop):

| Workload | SLO | Rates tried (rps) | Result | Time |
|---|---|---|---|---|
| `GET /` (static page) | p95 < 300 ms | 50, 100, 200, 400, 800, 1000 (all pass, p95 about 2 ms) | **No feasible experiment**: the SLO held up to the campaign's `max_rps` (1000), so capacity is at least 1000 rps | about 3 minutes |
| `POST /api/pizza` (recommendation; the New Test preset and `scripts/smoke_e2e.py` add the JSON body and QuickPizza's public demo token) | p95 < 300 ms, errors < 1% | run 1: 50 (p95 102 ms), 100 (153 ms), 200 (1.6 s), 150, 125, 112, 106 (467 ms). Run 2: 50, 100 (failed this time), 75, 88, 94 | **Objective reached**: capacity about 100 rps (run 1: ≈ 103, between 100 and 106; run 2: ≈ 97, between 94 and 100) | 2.5 to 3.5 minutes |

The `POST /api/pizza` run is the better demo: it finds a real knee (a third run, started from the app, gave ≈ 103 rps in 3.5 minutes). Results move by a few percent between runs because they are real measurements on a shared laptop; the report states the interval, not a single number. `python scripts/smoke_e2e.py` runs exactly that campaign through the frontend (section 10).

Stop and start again (data is kept in the Docker volumes):

```bash
docker compose -f infra/compose/docker-compose.yml down        # stop
docker compose -f infra/compose/docker-compose.yml up -d       # start again: earlier campaigns are still there
docker compose -f infra/compose/docker-compose.yml down -v     # stop and delete all data
docker compose -f infra/compose/docker-compose.yml logs -f coordinator harness-service   # follow the logs
```

After changing code, rebuild only the changed service: `docker compose -f infra/compose/docker-compose.yml up --build -d --no-deps frontend` (or `coordinator`, `agents-service`, `harness-service`). Without `--no-deps`, Compose also rebuilds and recreates the services it depends on whenever their sources changed. That is safe but interrupts a running campaign: the round in progress is recorded as cancelled and planned again, and the campaign continues.

## 5. Using the app

| Screen | What it shows | Data |
|---|---|---|
| **Sign in** | With development sign-in (`ATLAS_AUTH_MODE=dev`, the Compose default), any email; `dev@atlas.local` is the seeded user. With `ATLAS_AUTH_MODE=google`, **Sign in with Google**: who may sign in and who is an administrator are set on the coordinator (`ATLAS_ALLOWED_SIGN_IN`, `ATLAS_ADMIN_EMAILS`). A session lasts 12 hours and ends after 1 hour unused; the app then returns here. | live |
| **Services** | One row per tested target: last run, capacity, trend against the previous run of the same request (method and path), status. **Test** starts a new test for that target. A banner links to running campaigns. | live |
| **New Test** | Four steps (Source, Describe, Test Plan, Review). **I'll set the targets** takes the request's method, path, headers and JSON body, with one-click presets for QuickPizza. **User flow** checks a multi-step journey (log in → … → check out): **Let ATLAS draft it** writes the steps from a description of the journey and the service's API document (OpenAPI, or a text reference), and **I'll write the steps** builds them by hand. Either way you review every step, values passed between steps and the run size in the form; **Try it once** runs one journey first, and **Ask ATLAS to fix step N** repairs a failing step from the trial's result. See [User flows](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/user-flows.md). The right-hand **ATLAS Agent** panel shows the agents' decisions and, when the Request Understanding Agent needs more information, its question with an answer box. The campaign id is in the URL (`#/new/<id>`), so a refresh resumes the conversation. | live. **Running Endpoint** loads an allowlisted service without deploying anything (administrators manage the list in **Settings → Allowed endpoints**). **Git Repository** builds an https repository on an allowlisted Git host (github.com, gitlab.com, bitbucket.org and codeberg.org unless an administrator changes `ATLAS_ALLOWED_GIT_HOSTS`; branch, tag or commit; default branch when blank) from its top-level Dockerfile before each deployment |
| **Live Run** | The ATLAS mascot (green: within target, amber: needs attention, the globe cracks; red: failure, it sparks). It strains harder as the measured p95 nears the target. The page also shows the round's stages, branch A (plan → policy) and branch B (Compose file → authorize → deploy), KPIs, per-experiment charts, the capacity estimate and the event log. **Kill Switch** stops this campaign: the run is cancelled, the sandbox removed, and a partial report still written. | live |
| **Results** | For a user flow, **Overview** shows the verdict (PASS/FAIL), journeys completed, and a per-step timeline with the failing step, its reason and a response sample. Otherwise, tabs: **Overview** (verdict, how the test was defined, KPIs, latency vs load, diagnosis, recommendations), **Endpoints**, **Metrics** (every experiment with its plan, policy decisions and run), **Sandbox** (every deployment and its Compose file), **Logs**, **History** (the planner's history, Stop Evaluator decisions, policy decisions). **Download JSON** saves the report. | live; per-endpoint mix and peak CPU/memory are placeholders |
| **History** | Every campaign as a run, with capacity and p95 trends, filters and a two-run comparison. **Activity** at the bottom lists your campaigns' key events (submitted, approved, stopped, ended). | live |
| **About** | What ATLAS is and does: a load slider the mascot reacts to, how a test runs step by step, capabilities, current scope and the original sketch. Also reachable before signing in (**What is ATLAS?** on the sign-in page). | static |
| **Settings** | Themes (Notebook, Blueprint, Chalkboard, High contrast) and accessibility options. **About → Privacy** opens the privacy notice (`/privacy.html`): what ATLAS stores about people who sign in. **Platform** shows whether the coordinator is reachable, which services are stubbed (none in Compose) and who you are signed in as. Administrators get the **global kill switch** (in development, turn on **Act as admin**; with Google sign-in the role comes from `ATLAS_ADMIN_EMAILS`), which stops every active campaign and blocks new ones until re-enabled, and **Allowed endpoints**, the running services the Running Endpoint source may load: add an origin (with a note on whose service it is) or remove one you added. Entries from `ATLAS_ALLOWED_ENDPOINTS` are shown but can only be changed in the configuration; where editing is off, the whole list is read-only. | live |

Anything shown with an amber dashed **MOCK** or **PLACEHOLDER** tag is not backed by the backend yet. Signing in with a different email creates a separate user: each user sees only their own campaigns. The run slot is shared: the Policy Validator lets one load test run at a time, so a second campaign waits (`DEFERRED`) while another one measures.

## 6. Using the API directly

Interactive documentation: **http://localhost:9000/docs**. The same API is available through the frontend at `http://localhost:3000/api/...`.

```bash
curl -s -X POST localhost:9000/api/v1/campaigns -H 'content-type: application/json' \
  -d '{"intent": "Find the capacity of quickpizza for GET / with p95 under 300 ms"}'        # → "id", phase UNDERSTANDING
curl -s localhost:9000/api/v1/campaigns/<id>                                              # phase AWAITING_APPROVAL, spec_version
curl -s -X POST localhost:9000/api/v1/campaigns/<id>/approve -H 'content-type: application/json' -d '{"spec_version": 1}'
curl -s "localhost:9000/api/v1/campaigns/<id>/events?after=0"                             # timeline (poll with the last seq)
curl -s localhost:9000/api/v1/campaigns/<id>/history                                      # what the planner sees (MongoDB)
curl -s localhost:9000/api/v1/campaigns/<id>/report                                       # once it has ended
```

If the phase is `NEEDS_INPUT`, the agent's questions are in `pending_questions`; answer with `POST /api/v1/campaigns/<id>/messages` (`{"content": "..."}`). A structured draft can go with the intent as `"spec": {"target": {...}, "specs": [{"workload": {...}}]}`: values you send are kept as yours, and the agent fills the rest.

Main endpoints, by owner:

| Owner | Endpoints (`/api/v1/...`) |
|---|---|
| Saumya | `campaigns` (create, list, get, `approve`, `decline`, `stop`, `events`, `report`), `auth/config`, `auth/nonce`, `auth/google`, `auth/logout`, `auth/dev-login`, `me`, `admin/kill-switch`, `admin/users/{id}/sessions`, `/readyz` |
| Remi | `campaigns/{id}/messages` (answers to the agent), `draft`, `specs` |
| Lareina | `campaigns/{id}/planning`, `experiments`, `runs/{run_id}`, `history` |
| Akul | `targets`, `campaigns/{id}/deployments` |
| Yuanke | `campaigns/{id}/evidence`, `estimate`, `feedback`, `stop-decisions`, `policy-decisions` |

Development sign-in (`ATLAS_AUTH_MODE=dev`, the default): requests without headers act as `dev-user`. Add `-H 'X-Dev-User: someone'` to act as another user and `-H 'X-Dev-Role: admin'` for admin endpoints. With `ATLAS_AUTH_MODE=google` the coordinator ignores these headers and needs a session from `POST /api/v1/auth/google` ([api.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/api.md#health-and-authentication-saumya)).

The internal APIs (`localhost:9100`, `localhost:9200`) are published for debugging only; the frontend and scripts never call them. Their routes are listed in [src/agents-service/README.md](../src/agents-service/README.md) and [src/harness-service/README.md](../src/harness-service/README.md).

## 7. Where the data lives

| Data | Store | Table, collection or folder |
|---|---|---|
| Users, Google sign-in sessions (token hashes only), kill switch | PostgreSQL | `users`, `user_sessions`, `platform_settings` |
| Approved targets (QuickPizza seeded; each image the user approves a campaign for is added to their list) | PostgreSQL | `targets` |
| Campaigns: status, phase, lease, version, and the full working record (conversation, spec versions, rounds, budget) as JSONB | PostgreSQL | `campaigns` |
| Event log the UI polls | PostgreSQL | `campaign_events` |
| One document per experiment: proposal, policy decisions, runs, evidence, analysis feedback | MongoDB | `experiments` |
| Planning results (PROPOSE / STOP / FAILED with critique) | MongoDB | `planning_results` |
| Deployments with their Compose files and worker results | MongoDB | `deployments` |
| Final reports | MongoDB | `reports` |
| Harness working state: generated Compose files, deployment records, policy decisions, k6 scripts, raw metrics (`metrics.json.gz`), `evidence.json` | files | `runtime-artifacts/` in the folder you ran Compose from (ignored by git) |

**The planner's history.** Before every planning call the coordinator reads the campaign's earlier experiments from MongoDB and sends them in `PlanningContext.history`. Each entry is an `ExperimentSummary`: the proposal, whether the Policy Validator rejected it and why, the measured offered and achieved rates, p95 latency and error rate, the SLO results, and the Result Analysis Agent's findings and recommendations. The planner needs this to choose the next experiment: a capacity search narrows the interval between the highest rate that passed and the lowest that failed (in the `POST /api/pizza` run above: 50 and 100 passed, 200 failed, then 150, 125, 112 and 106 narrowed it to 100–106 rps), and a rejected proposal must not be repeated. Without it, every round would look like the first.

Look inside the databases:

```bash
docker compose -f infra/compose/docker-compose.yml exec postgres psql -U atlas -d atlas
#   \dt
#   SELECT id, status, phase, iteration, title FROM campaigns ORDER BY created_at DESC;
#   SELECT seq, type, message FROM campaign_events ORDER BY seq DESC LIMIT 10;

docker compose -f infra/compose/docker-compose.yml exec mongo mongosh -u atlas -p atlas --authenticationDatabase atlas atlas
#   db.experiments.find({}, {iteration: 1, status: 1, "evidence.offered_rps": 1, "feedback.findings": 1})
#   db.reports.countDocuments()
```

Restart survival: run a test, then `docker compose -f infra/compose/docker-compose.yml restart coordinator`. The campaign, its events, report and history are all still there (or run `python scripts/smoke_e2e.py --check <campaign_id>`). The runner resumes any campaign that was mid-round; the harness keeps its runs and deployments in `runtime-artifacts/`, so a restarted harness reconciles a run that was in flight instead of starting it again.

## 8. Development modes

**A. Everything in Docker (section 4).** The demo setup. Rebuild one service after a change with `up --build -d --no-deps <service>`.

**B. Simulated campaigns in Docker.** The coordinator's built-in stubs answer for agents-service and harness-service with the same contracts and a simulated service whose capacity is 320 rps. No k6, no deployments, a campaign in about a minute; useful for frontend work.

```bash
ATLAS_STUB_SERVICES=agents,harness docker compose -f infra/compose/docker-compose.yml up -d coordinator
docker compose -f infra/compose/docker-compose.yml up -d coordinator     # back to the real services
```

**C. Databases (and optionally the services) in Docker, coordinator and frontend on your machine (hot reload).**

```bash
docker compose -f infra/compose/docker-compose.yml up -d postgres mongo

cd src/coordinator-service
uv sync
export ATLAS_POSTGRES_URL=postgresql+asyncpg://atlas:atlas@localhost:15432/atlas
uv run python -m atlas_persistence.migrate                 # schema + seed data
ATLAS_STORE=database uv run python -m atlas_coordinator    # http://localhost:9000, agents and harness stubbed

cd src/frontend                                            # in another terminal
npm install
npm run dev                                                # http://localhost:3000, proxies /api to :9000
```

To use the real services from a coordinator on your machine, also start them (`docker compose ... up -d agents-service harness-service`) and run the coordinator with `ATLAS_STUB_SERVICES= ATLAS_AGENTS_URL=http://localhost:9100 ATLAS_HARNESS_URL=http://localhost:9200`.

**D. No Docker at all.** `uv run python -m atlas_coordinator` with the default `ATLAS_STORE=memory` keeps everything in the process (lost on restart), with the stubs; `npm run dev` serves the frontend against it. agents-service also runs on its own (`cd src/agents-service && uv run python -m atlas_agents`); the harness needs Docker for real runs.

## 9. Configuration

Coordinator (`ATLAS_*` environment variables; full list in `src/coordinator-service/.env.example`):

| Variable | Default | Meaning |
|---|---|---|
| `ATLAS_STORE` | `memory` | `database` = PostgreSQL + MongoDB (Compose sets this) |
| `ATLAS_POSTGRES_URL` | `postgresql+asyncpg://atlas:atlas@localhost:5432/atlas` | campaign state |
| `ATLAS_MONGO_URL` | `mongodb://atlas:atlas@localhost:27017/atlas?authSource=atlas` | evidence store |
| `ATLAS_MONGO_DATABASE` | `atlas` | MongoDB database name |
| `ATLAS_MIGRATE_ON_START` | `false` | apply migrations when the coordinator starts (local convenience; Compose uses `migrate`) |
| `ATLAS_HISTORY_LIMIT` | `20` | most recent experiments in the planner's history |
| `ATLAS_STUB_SERVICES` | `agents,harness` (Compose: empty) | services the coordinator answers itself |
| `ATLAS_AGENTS_URL`, `ATLAS_HARNESS_URL` | `http://agents-service:9100`, `http://harness-service:9200` | where the real services are |
| `ATLAS_RUN_POLL_SECONDS`, `ATLAS_READINESS_POLL_SECONDS` | `5` (Compose: `3`, `2`) | how often a run and a deployment are polled |
| `ATLAS_SERVICE_CPU`, `ATLAS_SERVICE_MEMORY_MB` | `0.5`, `256` | size of the service under test |
| `ATLAS_CAPACITY_PRECISION` | `0.10` | stop when the capacity interval is this narrow |
| `ATLAS_DEV_USER_ID`, `ATLAS_DEV_USER_ROLE` | `dev-user`, `user` | the development sign-in |
| `ATLAS_AUTH_MODE` | `dev` | `dev`: the `X-Dev-*` headers pick the user. `google`: Google ID tokens and session cookies |
| `ATLAS_GOOGLE_CLIENT_ID`, `ATLAS_PUBLIC_ORIGINS` | empty | google mode, both required: the OAuth client ID, and the exact origins the UI is served from (other origins cannot write) |
| `ATLAS_ADMIN_EMAILS`, `ATLAS_ALLOWED_SIGN_IN` | empty | google mode: administrators, and who may sign in (empty: any verified Google account). Emails, or `@domain` for a Workspace domain; only Gmail, Workspace and service accounts match |
| `ATLAS_SERVICE_SIGN_IN` | empty | google mode: service accounts that may sign in without a nonce (the public smoke test) |
| `ATLAS_SESSION_HOURS`, `ATLAS_SESSION_IDLE_MINUTES` | `12`, `60` | google mode: session length, and inactivity after which it ends |
| `ATLAS_SIGN_IN_PER_MINUTE`, `ATLAS_TRUSTED_PROXY_HOPS` | `10`, `0` | google mode: sign-in attempts per client per minute; proxies in front that append to `X-Forwarded-For` (0: use the connection's address) |

agents-service (details in [its README](../src/agents-service/README.md)):

| Variable | Default | Meaning |
|---|---|---|
| `ATLAS_REQUEST_UNDERSTANDING` | `auto` | Gemini when `GEMINI_API_KEY` is set and a test call at start-up succeeds, rules otherwise (`gemini` / `rules` to force) |
| `ATLAS_PLANNING` | `rules` | `gemini` uses Lareina's model planner (characterization objectives only, for now) |
| `ATLAS_PROVISIONING` | `gemini` | Gemini-generated Compose; `template` explicitly selects offline test generation |
| `ATLAS_PLANNER_DURATION_SECONDS`, `ATLAS_PLANNER_WARMUP_SECONDS` | `20`, `5` | length of each experiment; shorter makes demos faster, longer makes measurements steadier |
| `GEMINI_API_KEY` | unset | read from `../secrets/atlas.env` if that file exists |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | free-tier models only (`ATLAS_GEMINI_ALLOWED_MODELS`); a model outside the configured allowlist is refused |
| `ATLAS_GEMINI_TIMEOUT_SECONDS` | `90` | per model call; rate limits (429) and server errors are retried with backoff. The coordinator waits up to 300 s for an agent that may call Gemini |

harness-service (details in [its README](../src/harness-service/README.md)): `ATLAS_RUNTIME_DIR` (Compose: `${PWD}/runtime-artifacts`, mounted at the same path), `ATLAS_K6_IMAGE` (`grafana/k6:1.0.0`), `ATLAS_K6_CPU` / `ATLAS_K6_MEMORY_MB` (`1.0` / `512`), `ATLAS_PROBE_MODE` (Compose: `network`), `ATLAS_READINESS_TIMEOUT_SECONDS` (`90`), `ATLAS_MAX_CONCURRENT_RUNS` (`1`), `ATLAS_PREPULL_IMAGES`.

Frontend: `ATLAS_API_URL` is where the dev server (`src/frontend/.env.example`) or nginx (`docker run -e ATLAS_API_URL=...`) proxies `/api`. In the container, `ATLAS_DEV_USER_HEADER` and `ATLAS_DEV_ROLE_HEADER` set what nginx forwards as `X-Dev-User` and `X-Dev-Role`: the browser's headers by default, nothing when set to an empty value (for a coordinator in google mode).

Compose: `infra/compose/.env` (copy `.env.example`) overrides the local database passwords, the stub setting, the poll intervals and the agent settings. These are laptop-only credentials; cloud deployments will use secrets.

## 10. Running the checks

| Check | Command | Expect |
|---|---|---|
| Coordinator unit + integration tests, in-memory | `cd src/coordinator-service && uv run pytest` | all pass; database variants skipped |
| The same tests on PostgreSQL + MongoDB | start the databases (`... up -d postgres mongo`), then `ATLAS_TEST_POSTGRES_URL=postgresql+asyncpg://atlas:atlas@localhost:15432/atlas_test ATLAS_TEST_MONGO_URL='mongodb://root:atlas-root@localhost:27017/?authSource=admin' uv run pytest` | every integration test runs twice (memory and database), plus restart, concurrency and storage tests |
| Coordinator lint | `uv run black --check --line-length 120 atlas_coordinator tests && uv run flake8 --max-line-length 120 atlas_coordinator tests` | clean |
| agents-service tests | `cd src/agents-service && uv run pytest` | all pass |
| harness-service API, policy and result-processor tests | `cd src/harness-service && uv run pytest tests/unit/test_basic_policy.py tests/unit/test_k6_result_processor.py tests/unit/test_harness_api.py` | all pass |
| Repository-wide tests (contracts, agents, harness) | from the root, in a venv with `requirements-provisioning.txt` plus `fastapi`, `pydantic-settings` and `httpx`: `python -m pytest` | all pass (a few integration tests skip without Docker or k6) |
| Frontend type check and build | `cd src/frontend && npm run build` | builds `dist/` |
| End to end through the frontend | with the Compose stack up: `python scripts/smoke_e2e.py` (`--workload root` for `GET /`) | every line PASS: page served, proxy, targets, a full real campaign (2.5 to 3.5 minutes), report, history, events |
| Persistence across a restart | `docker compose -f infra/compose/docker-compose.yml restart coordinator`, then `python scripts/smoke_e2e.py --check <id>` | PASS |

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker Desktop and approve its password prompt if it asks. |
| `port is already allocated` | Something else uses 3000, 9000, 9100, 9200, 5432 or 27017. Stop it, or change the left side of the `ports:` mapping in `infra/compose/docker-compose.yml`. |
| Compose warns `The "PWD" variable is not set` | Run Compose from a normal terminal in the repository root; the harness's run folder is `${PWD}/runtime-artifacts`. |
| Red "Coordinator offline" banner in the app | The coordinator is not reachable: `docker compose ... ps` and `docker compose ... logs coordinator`. In modes C/D, start it. |
| Coordinator never becomes healthy | It waits for `migrate`, `mongo`, `agents-service` and `harness-service`: `docker compose ... ps -a` shows which one is not healthy; check its log. |
| Coordinator exits with a database error | `migrate` failed or was skipped: `docker compose ... logs migrate`; in mode C run `uv run python -m atlas_persistence.migrate`. |
| The agent asks a question instead of showing a plan | Request Understanding asks when the endpoint or SLO is missing; without Gemini it only uses what you state, with Gemini it also infers ("home page" → `GET /`). Answer in the agent panel with the endpoint and SLO (for example *"GET /, p95 under 300 ms"*), use **I'll set the targets**, or add a Gemini key. |
| A Gemini key is set but `curl localhost:9100/readyz` shows `"request_understanding":"rules"` | The start-up test call failed; `gemini_unavailable` says why (for example `402 ... prepayment credits are depleted`, a model that is not on the free tier, or a daily free-tier limit). The service keeps working on rules. After fixing it, `docker compose -f infra/compose/docker-compose.yml up -d --no-deps --force-recreate agents-service`. |
| The first round waits a long time at deployment | The harness is still pulling the QuickPizza or k6 image on first start: `docker compose ... logs harness-service`. Later rounds start in seconds. |
| A campaign stops after one experiment with "the request is wrong, not the load" | Nearly every response was an HTTP 4xx (other than 408/429), for example 404 for a path the service does not have (QuickPizza has `/` and `/api/pizza`, not the `GET /api/items` used as an example in the agent's question). The report names the status and what to check (404: path, 401/403: authentication, 405: method, 400/415/422: body). Fix the request and start a new test. |
| Understanding takes a minute or more with Gemini | The free tier sometimes answers `503 high demand` or `429`; agents-service retries with backoff (`docker compose ... logs agents-service` shows the retries). It usually answers in about a second. |
| Every rate fails and the result is "the SLO fails even at 1 rps" | The SLO is tighter than the service's baseline latency (QuickPizza's `POST /api/pizza` takes about 100 ms even unloaded). Use a reachable SLO, such as p95 under 300 ms. |
| A campaign waits with `DEFERRED` policy decisions | Another campaign holds the single run slot; it continues when that run ends. |
| `docker compose down` reports that network `atlas-local` has active endpoints | A service under test or a k6 container from an interrupted run is still attached. List them with `docker ps -a --filter network=atlas-local` and remove them with `docker rm -f <name>`, then run `down` again. |
| `runtime-artifacts/` keeps growing | Raw k6 metrics are compressed after processing, but every run keeps its folder. With the stack down, delete the folder to reclaim space (the campaign data in the databases is unaffected). |
| MongoDB `Authentication failed` after changing passwords | The init scripts only run on an empty volume. `docker compose ... down -v` (deletes data) and start again. |
| Campaign stays at `UNDERSTANDING` | The workflow runner is off (`ATLAS_WORKFLOW_ENABLED=false`) or crashed; check the coordinator log. |
| A Running Endpoint request is rejected with "not on the platform's allowlist" | ATLAS loads only allowlisted endpoints. An administrator adds the origin in **Settings → Allowed endpoints** (turn on "Act as admin" in development). Origins in `ATLAS_ALLOWED_ENDPOINTS` on the harness are always allowed and can only be changed there (comma-separated, e.g. `http://quickpizza:3333,https://staging.example.com`; restart the harness). Where editing is off (`ATLAS_ENDPOINT_ALLOWLIST_EDITABLE=false`, as on GKE), use the variable. From the harness container, `localhost` is the container itself: use the service's name on the `atlas-local` network or `host.docker.internal` for a service on your laptop. |
| A Git Repository request is rejected with "ATLAS builds repositories only from these Git hosts" | ATLAS clones only from allowlisted Git hosts, so a repository link cannot be used to reach the platform's own network. Add the host name to `ATLAS_ALLOWED_GIT_HOSTS` on the harness (comma-separated exact names, e.g. `github.com,git.example.edu`; setting it replaces the default list) and restart it. |
| Frontend shows an old version | `docker compose ... up --build -d frontend`; in the browser, reload without cache. |
| Signed in but no campaigns | You signed in with a different email; campaigns are private per user. Sign out and use `dev@atlas.local`. |

## 12. Implemented components and remaining boundaries

| Component | Owner | Code | In the Compose stack |
|---|---|---|---|
| Frontend | everyone | `src/frontend` | real |
| Coordinator: API, workflow, Stop Evaluator, report | Saumya | `src/coordinator-service` | real |
| PostgreSQL + MongoDB storage, migrations, history | Saumya | `shared/persistence`, `src/coordinator-service/atlas_coordinator/store` | real |
| Request Understanding Agent | Remi | `src/agents-service/atlas_agents/request_understanding` | real agent; its model call is Gemini with a key, otherwise the rule-based extractor (`runtime/rules.py`) |
| Request Validator | Remi | `src/harness-service/atlas_harness/request_validator` | real |
| Experiment Planning Agent (uses `PlanningContext.history`) | Lareina | `src/agents-service/atlas_agents/planning` | real agent with its critic loop and checks; rule-based bisection backend by default, Gemini backend with `ATLAS_PLANNING=gemini` |
| Experiment Executor (k6) | Lareina | `src/harness-service/atlas_harness/executor` | real, k6 in containers |
| Provisioning Agent | Akul | `src/agents-service/atlas_agents/provisioning` | real agent; Gemini-generated Compose by default, explicit offline mode with `ATLAS_PROVISIONING=template` |
| Provisioning Worker (Docker Compose) | Akul | `src/harness-service/atlas_harness/provisioning_worker` | real |
| Policy Validator | Yuanke | `src/harness-service/atlas_harness/policy_validator/basic.py` | implemented: deterministic workload/budget checks and persisted authorizations; active-run checks do not provide distributed admission |
| Result Processor | Yuanke | `src/harness-service/atlas_harness/result_processor/k6.py` | implemented: measurement-phase metrics, evidence quality and flow verdicts; sample-size/generator-resource checks remain limitations |
| Result Analysis Agent | Yuanke | `src/agents-service/atlas_agents/analysis/service.py` | implemented: rules backend or Gemini analysis with history, deadlines and cited experiment IDs |

The components use shared contracts. Kubernetes targets and Google sign-in are implemented; frontend calibration/endpoint-breakdown previews remain limited, and full high availability is not established. Local rules-mode runs and contract-test stubs do not demonstrate live model accuracy. See [current limitations](../README.md#model-pipeline-and-limitations) and each component README.

Further reading: [docs/design/README.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/README.md) (design index), [database.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/database.md), [decisions.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/decisions.md), [src/coordinator-service/README.md](../src/coordinator-service/README.md), [src/agents-service/README.md](../src/agents-service/README.md), [src/harness-service/README.md](../src/harness-service/README.md), [src/frontend/README.md](../src/frontend/README.md).


### Multiple campaigns and incomplete load delivery

A request containing multiple tests opens **Request overview** after approval. It shows every campaign in the
request, its current phase, requested and achieved requests per second, p95 latency, HTTP errors and measurement
quality. Click a test name to open its live view or results. **All campaigns & progress** returns to the group.
Existing linked campaigns are grouped too, including when opened from History.

Only VALID evidence contributes to capacity bounds or completes a characterization objective. The existing
processor marks achieved throughput below 90% of the requested rate as PARTIAL; the coordinator also checks this
floor when achieved throughput is supplied. Incomplete measurements remain visible but cannot establish capacity
at the requested rate. Successful HTTP responses alone do not prove that the target load was delivered.
Historical summaries and downloaded reports are recalculated using these rules; original stored events remain
an audit trail of what happened at the time. Parallel campaigns share the laptop's resources.


### Shared form settings and conflicts

In **I'll set the targets**, objective, endpoint, headers, SLOs and execution limits apply to every campaign
extracted from the description. Distinct rates in the description stay per campaign (leave the form's single
Target req/s blank for a multi-rate request). **Total request budget (USD)** is divided evenly among campaigns,
with leftover cents allocated in campaign order; $20 over three campaigns becomes $6.67, $6.67 and $6.66.
Max experiments is a per-campaign cap. Platform limits still apply.

If an extracted description value conflicts with the form, ATLAS pauses before validation/approval and lists
conflicting fields. Reply **Use form values** or **Use description values**. Only conflicting fields are resolved;
other shared settings remain in force. These choices persist through clarification rounds. Review edits submit
the reviewed campaign specs rather than reinterpreting the original conflicting description.

### Parallel campaign setup

The coordinator advances up to four campaigns concurrently by default, including planning and provisioning. A slow model call occupies one slot; other campaigns continue and queued campaigns take the next available slot. Each campaign still follows its own ordered workflow, with planning and provisioning running together within a round. Set `ATLAS_WORKFLOW_CONCURRENCY` (1–32) in the Compose environment to change the number of slots per coordinator. This controls orchestration concurrency, not the number of running load-test containers. Parallel load tests still share the laptop’s resources.

### Fill targets from a description

On New Test → Describe, enter the endpoint, SLO, and load levels, then choose **Fill from description**. This previews the Request Understanding Agent’s interpretation without creating campaigns or starting containers. Shared fields fill with common values; multiple fixed-rate campaigns have separate editable requests-per-second inputs. Values not specified in the description can use platform defaults.

Manual form edits are preserved. If explicit description values conflict with them, choose **Keep my edits** or **Use description for these fields**. After changing the description, fill the form again to refresh the preview. Use explicit rate units, such as “1k, 3k, and 7k requests per second.” Then choose **Validate reviewed targets**, review the validated plan, and approve it to launch. The total request budget is divided across campaigns.
