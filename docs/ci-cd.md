# CI/CD pipeline (MS4 and overlapping MS5 work)

The pipeline reuses the team's application tests and adds focused tests for its
release-safety checks. Application test development and continuous training remain
separate work. Current identities, grants and variables are in the
[deployment configuration](ci-cd-setup.md).

## Requirements and jobs

Sources: [MS4](https://harvard-iacs.github.io/2026-AC215/milestone4/) and
[MS5](https://harvard-iacs.github.io/2026-AC215/milestone5/).

| Requirement | Implementation |
| --- | --- |
| MS4 builds and linting | Four Docker images, frontend production build, Flake8 style/correctness lint, ESLint and TypeScript checks |
| Automated unit/integration/system tests | Existing contracts, services, frontend, database, Docker and HTTP smoke suites |
| Coverage and results | 70% aggregate backend line + branch gate (above MS4's 50%); JUnit, XML/JSON/HTML coverage and gap reports |
| MS5 exposed API checks on PRs | Existing smoke campaign through frontend/nginx and the coordinator's HTTP API |
| MS5 deploy-on-main | Reusable deployment workflow after successful main CI, with the repository CD gate enabled |

`ci.yml` handles pushes, PR updates and manual dispatch. For a feature branch with
an open PR, the push run only performs event selection and the PR run executes the
checks. Standalone branch pushes, main pushes and manual runs execute the full
suite. A failed PR lookup fails the event job; it cannot silently report a green
**CI passed** result. A first push immediately followed by opening a PR may still
produce two runs, since the PR did not exist at push time.

The backend job calls `scripts/test_backend.sh`, the same entry point used locally,
with `ATLAS_TEST_MARKERS="not docker"` and reports written to `reports/`. It preserves
the 50% checks for each service and API package alongside the 70% overall gate.
The separate backend-only workflow is consolidated into this pipeline.

The backend job uses disposable PostgreSQL/MongoDB containers and fails tests
instead of silently skipping database cases. The root pytest configuration covers
all three services, contracts, script/infrastructure tests and existing helper
imports. CI installs pinned dependencies from `requirements-ci.txt`. Before using
them, it recompiles the input against current package declarations and fails on a
diff; it also checks each service's `uv.lock` against its metadata. The universal
resolution is consistent on Linux and macOS. Existing pins are retained unless
requirements change or an explicit upgrade is requested. This checks declared
dependency compatibility; the shared CI environment does not claim exact version
parity with every service image. pytest is explicitly aligned to the coordinator's
current 9.1.1 dev lock.

Frontend installation uses `npm ci`; ESLint checks JavaScript/TypeScript and React
Hooks with zero warnings allowed, followed by TypeScript checks, unit tests and a
production build. Flake8 enforces E/F/W checks with a 120-character line limit;
E203/W503 allow Black-compatible formatting, E704 allows compact Protocol stubs,
and two demo scripts allow imports after their intentional path bootstrap.
The container job runs the existing Docker/k6 tests, builds each application image
once, and starts Compose. The migration service reuses the coordinator image.

The required system test (`scripts/smoke_live.py --agent-mode rules`) uses real HTTP,
nginx, the coordinator, PostgreSQL/MongoDB, agent and harness services, a QuickPizza
Docker target and k6. It refuses coordinator stubs, runs one characterization at
10 requests/second, and requires valid measurements, successful analysis, persisted
history/report and cleaned deployments. Rules/template agents keep PR checks
credential-free. Failures produce JUnit results, including timeouts and cleanup errors.
This does not test browser DOM interactions.

### Live Gemini campaign

`live-ai.yml` uses the same system test with all four agents explicitly set to
`gemini`: request understanding, planning, provisioning and analysis. It rejects
fallbacks and requires successful Gemini analysis with usage metadata. It runs only
from `main`, either by manual dispatch or on every main push when the repository
variable `LIVE_AI_TESTS_ENABLED=true` is configured. A merge into main triggers that
push. It is a separate opt-in check, not a required PR check or deployment gate.

To activate it after this workflow reaches main:

1. Add an Actions secret named `GEMINI_API_KEY` for an approved Gemini Developer API project.
2. Optionally set `LIVE_AI_GEMINI_MODEL` to a model accepted by the application's allowlist;
   the default is `gemini-3.1-flash-lite`.
3. Manually run **Live AI campaign** on main and inspect `live-ai-reports` and the job summary.
4. Set `LIVE_AI_TESTS_ENABLED=true` to run it on subsequent main pushes.

Missing credentials fail setup instead of reporting an AI test pass. PR events
never receive the key. The test uses disposable runner containers and databases;
the key is passed only to agent startup, not image builds or report artifacts.
It creates one experiment at 10 rps with a 30-second runtime limit and a $0.10
application campaign budget. These are application execution limits, **not** a
provider billing cap: model calls, retries and runner time can incur usage. Use
provider quotas/billing controls for that. Model availability, quota and output
validity can fail this separate check. No live Gemini result is claimed until a
credential-backed run succeeds.

Download `backend-reports`, `frontend-reports` and `container-reports` from Actions.
Coverage measures lines and branches across all Python application/shared packages, including unimported
modules; no application modules are excluded to increase the percentage. HTML
shows missing lines, JSON includes function details, and `coverage-gaps.md` lists
functions/modules needing tests. External LLM, Kubernetes and GCS calls may be
mocked even in covered code. Use **CI passed** as the required PR check.

## Local checks and lock maintenance

Use Python 3.12, uv 0.13.10, Node 22 and Docker Compose. From the repository root:

```bash
uv venv --python 3.12
uv pip compile --python-version 3.12 --universal requirements-ci.in -o requirements-ci.txt
git diff --exit-code -- requirements-ci.txt
uv pip sync requirements-ci.txt
.venv/bin/flake8 src shared scripts infra/kubernetes/databases
ATLAS_TEST_PYTHON=.venv/bin/python bash scripts/test_backend.sh
cd src/frontend
npm ci --no-audit --no-fund
npm run lint
npm run typecheck
node --test tests/*.test.mjs
npm run build
```

When package declarations or tooling change, run the compile command and commit
its reviewed output. For a deliberate package upgrade, add `--upgrade-package NAME`.
Service images retain their own frozen production locks.

To include database tests, point these variables at **disposable test databases**;
the suite truncates test data:

```bash
export ATLAS_TEST_POSTGRES_URL='postgresql+asyncpg://atlas:atlas@localhost:5432/atlas_test'
export ATLAS_TEST_MONGO_URL='mongodb://root:atlas-root@localhost:27017/?authSource=admin'
ATLAS_TEST_PYTHON=.venv/bin/python ATLAS_TEST_MARKERS="not docker" \
  ATLAS_TEST_REPORT_DIR=reports bash scripts/test_backend.sh
```

Run container-job commands on a disposable runner or isolated Compose project.
Its `down --volumes` must not target a development stack containing wanted data.

## Deployment behavior

`CD_ENABLED=true` is configured after the coordinator schema-status bootstrap.
A successful main push calls `deploy.yml` in the main-only `production` environment.
The first complete automatic GKE deployment succeeded on December 3, 2026 after
correcting the OIDC environment condition; see the [verified configuration](ci-cd-setup.md).
Cloud Build receives only tracked `src`, `shared` and `.dockerignore`; credentials
are excluded. Images are tagged with the tested commit and deployed by digest.
Deployments are serialized and not interrupted by newer pushes; superseded commits
skip rollout.

The deploy job installs the coordinator's locked runtime dependencies to interpret
Alembic migration heads. Before changing any image it uses Kubernetes service-proxy
GET requests to obtain:

- `/readyz`: Google authentication must be live, with no stubbed production services.
- `/readyz/campaigns`: a valid zero active-campaign count.
- `/readyz/schema`: actual database revisions matching the **incoming release's**
  Alembic heads exactly. Missing, behind, ahead or unavailable schema state blocks rollout.

`/readyz/schema` is read-only and returns only revision IDs. A database failure or
memory-only store returns 503 without exposing database details. It is separate
from `/readyz`, so normal probes never query the database. Like `/readyz/campaigns`,
it has no sign-in requirement and is not forwarded by frontend nginx.

There are no development admin headers, pod-exec calls, database credentials or
migration-write permissions in CD. The preflight is not a distributed maintenance
lock; use a quiet release window for the single-owner harness.

Images change, and the frontend image is patched atomically with its HTTP
`/` readiness probe on port 3000. This checks nginx's static app independently
of the coordinator, so a backend outage does not remove the frontend Service
endpoints or prevent the app from showing its offline state. The post-rollout
`/healthz` and `/readyz` checks still verify the coordinator path end to end.
Existing environment, Secrets, service
accounts, other probes, replicas and PVCs are preserved. The frontend probe must
succeed before Kubernetes considers its rollout ready. Rollouts finish
sequentially, then frontend proxy health/readiness responses are checked for up
to 60 seconds (3-second intervals, each request bounded by the remaining deadline).
Transient connection, malformed-response and not-ready failures are retried;
non-Google auth or stubbed/unspecified services fail immediately. Every attempt
is recorded in `post-check-attempts.jsonl`. On failure,
previous images are restored on a best-effort basis (the frontend readiness probe
remains installed); image mappings and evidence
are uploaded. Loss of cluster access or abrupt runner termination can require
manual restoration from `previous-images.tsv`.

## Bootstrap and schema-changing releases

The existing cluster has completed this bootstrap; see the
[verified configuration](ci-cd-setup.md). For a new cluster or an older coordinator,
keep CD disabled until the coordinator exposes `/readyz/schema`. The first image
containing it must be rolled out once by an authorized operator using the existing
[manual deployment procedure](../infra/kubernetes/application/README.md).
Use the reviewed migrations/image; do not bypass the preflight or grant pod-exec
to the GitHub deployer as a bootstrap shortcut.

After the manual bootstrap, verify the internal endpoints through the API server:

```bash
kubectl -n atlas get --raw /api/v1/namespaces/atlas/services/coordinator:9000/proxy/readyz
kubectl -n atlas get --raw /api/v1/namespaces/atlas/services/coordinator:9000/proxy/readyz/campaigns
kubectl -n atlas get --raw /api/v1/namespaces/atlas/services/coordinator:9000/proxy/readyz/schema
```

Confirm Google sign-in is live, no campaigns are active, and database revisions
match the intended release, then set the repository variable `CD_ENABLED=true`.
For future schema-changing releases, an operator applies reviewed migrations
before CD runs. Plan backward-compatible migrations and recovery separately;
rolling back images does not roll back the database. The guard refuses both an
outdated database and an unknown/newer revision.

The application pipeline targets GKE and promotes the same frontend image to the public Cloud Run service.
[MS5 delivery](../MS5README.md) tracks scaling evidence and the separate, explicitly enabled model-release workflow.

## Deployment logs, retries and recovery

The existing production workflow retains its current build, preflight and four-service
GKE rollout. Existing application, database, container and campaign tests remain the CI gate.
No staging environment or additional cloud identity is required by this change.

Every deployment records UTC timestamp, commit, workflow run/attempt, phase, command
attempt, duration and outcome in `reports/deploy-events.jsonl`. The step summary and
`deployment-outcome.txt` distinguish `success`, `failed_before_mutation`,
`failed_but_recovered` and `rollback_failed`. A failed deployment remains a failed
workflow even when recovery succeeds. Kubernetes command stderr is not persisted;
status diagnostics provide the failure reasons without raw application output.

Read-only Kubernetes commands retry recognized transient connection errors, HTTP 429
and server errors up to four attempts, with exponential backoff and jitter. Permissions,
missing resources and unknown command failures stop immediately. Mutations, Cloud Build
submission and failed tests are not retried. Frontend checks retain their bounded polling
for startup/readiness and transient transport errors, but reject unsafe auth/stub settings
and permanent API errors immediately.

Forward deployment has a 30-minute command deadline. Recovery gets a separate 17-minute
budget; every subprocess has a timeout. The job timeout is 75 minutes to allow the existing
20-minute Cloud Build limit, rollout, recovery, setup and artifact upload. Forced runner
termination or cancellation can still prevent the EXIT handler from finishing: this is
best-effort in-job recovery, not an independent recovery service.

Before rollback, diagnostics save allowlisted deployment/pod status and event reason,
count and timestamp for the four services. They exclude raw logs, environment, full pod
specs, free-text messages and unrelated workloads. Missing diagnostics never prevent
recovery. Namespace-scoped pod/event read permissions are in the existing deployer Role.
GitHub retains deployment artifacts for 90 days (subject to organization retention limits),
with distinct artifact names for rerun attempts.

On failure, all touched services receive their saved previous image, including a service
whose update returned an ambiguous error. Recovery checks the exact previous image,
rollout readiness and frontend health/Google-auth/no-stubs checks. Each service is attempted
even if another fails. Rollback restores images only; it does not undo schema changes or
other configuration. The existing frontend readiness probe remains `/`.

For `rollback_failed`, inspect the before/after diagnostics and `previous-images.tsv`,
check the namespace's live deployment images/readiness, and restore the recorded images
using the existing operator procedure. Do not rerun a deployment until recovery is verified.
The active-campaign preflight still requires a quiet deployment window; it is not an atomic
admission gate. The public frontend is promoted to Cloud Run after GKE checks pass; see
[public frontend deployment and recovery](cloud-run-ci-cd-setup.md). No canary or CT workflow is added.

Release-script tests use a fake Kubernetes CLI to exercise transient/permanent errors,
ambiguous writes, diagnostic ordering, successful recovery, failed recovery and deadlines.
They do not deliberately fail a live production deployment. Live evidence for the new
behavior must be collected after this PR is merged and deployed.

## MS5 additions

CPU model/data/serving and release tests are now a required CI job. API and overall backend line coverage are independently gated at 70%, alongside the existing combined and per-package gates. See [MS5](../MS5README.md) for live evidence status; an implemented workflow is not proof of a successful cloud run.
