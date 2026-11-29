# CI/CD pipeline (MS4 and overlapping MS5 work)

For the configured identities and current deployment activation status, see
[the setup status](ci-cd-setup.md).

This change wires the **existing** application tests into GitHub Actions. It does
not add test cases, change application behavior, or implement continuous training.
The ML pipeline under `ml/request-extraction` remains owned separately.

## Requirements covered

Sources: [MS4](https://harvard-iacs.github.io/2026-AC215/milestone4/) and
[MS5](https://harvard-iacs.github.io/2026-AC215/milestone5/).

| Requirement | Pipeline implementation |
| --- | --- |
| MS4: validate every push/PR | `.github/workflows/ci.yml` has unfiltered push and pull-request triggers |
| Builds and linting | Four Docker images, frontend production build, Python correctness lint, TypeScript static checks |
| Existing unit/integration/system tests | Contracts, all three Python services, frontend unit tests, PostgreSQL/MongoDB integration, Docker provisioning/k6 integration, existing HTTP smoke script |
| Results and coverage | JUnit artifacts and backend coverage in XML, JSON and browsable HTML; 70% line coverage enforced (above MS4's 50%) |
| MS5: tests for every application container | Coordinator, agents, harness and frontend existing suites; all four images built |
| MS5: exposed-API integration on PRs | `scripts/smoke_e2e.py` calls the containerized frontend/nginx and coordinator API |
| MS5: deploy on merge to main | Successful main push calls the reusable GKE deployment workflow once configured |

The frontend check uses the existing TypeScript compiler; this change does not
introduce ESLint. The existing smoke script exercises HTTP through nginx, not a
browser DOM. Browser interaction tests and any remaining test-authoring work are
outside this pipeline change. Cloud LLM calls, real model inference and the ML
training/serving container are outside this CI/CD scope.

## Jobs and reproducibility

The backend job runs tests against disposable PostgreSQL and MongoDB service
containers, so database cases cannot silently skip for missing connection URLs.
The root pytest configuration now includes coordinator tests and handles duplicate
test filenames plus the existing sibling-helper imports. Test implementations are
unchanged.

Python test dependencies are pinned in `requirements-ci.txt`, generated from
`requirements-ci.in`. Service Docker builds continue to use their existing frozen
`uv.lock` files. Frontend installation uses the existing `package-lock.json`.
To refresh the test lock deliberately:

```bash
uv pip compile --python-version 3.12 requirements-ci.in -o requirements-ci.txt
```

The container job enables the existing opt-in Docker tests, then builds each
application image once (the migration service reuses the coordinator image).
The smoke test uses real HTTP, frontend/nginx, coordinator workflow, PostgreSQL
and MongoDB, with `agents,harness` stubbed inside the coordinator. The actual agents
and harness containers must still start and pass their health checks; their own
logic is covered by their existing unit and Docker integration tests. No cloud
credentials are required for CI, including fork PRs.

Download `backend-reports`, `frontend-reports` and `container-reports` from the
Actions run for test results, coverage and Compose logs. Protect `main` with the
**CI passed** required check. That check fails if any required job fails or skips.

## Run the checks locally

From the repository root, using Python 3.12, uv, Node 22 and Docker Compose:

```bash
uv venv --python 3.12
uv pip sync requirements-ci.txt
.venv/bin/flake8 src shared scripts infra/kubernetes/databases
.venv/bin/pytest -m 'not docker and not database' --cov --cov-report=term-missing
cd src/frontend
npm ci --no-audit --no-fund
npm run typecheck
node --test tests/*.test.mjs
npm run build
```

For database tests, provide **disposable test databases** (the tests truncate data):

```bash
export ATLAS_TEST_POSTGRES_URL='postgresql+asyncpg://atlas:atlas@localhost:5432/atlas_test'
export ATLAS_TEST_MONGO_URL='mongodb://root:atlas-root@localhost:27017/?authSource=admin'
.venv/bin/pytest -m 'not docker' --junitxml=reports/backend.xml \
  --cov --cov-report=term-missing --cov-report=xml --cov-report=html \
  --cov-report=json:reports/coverage.json
```

Run the container job's commands on a disposable runner or a machine without an
existing `atlas` Compose stack occupying ports 3000/9000/9100/9200/15432/27017.
Do not run its `down --volumes` against a development stack containing wanted data.
The Docker integration tests create uniquely named workloads and clean them up.

## Enable MS5 deployment

CI works immediately when this branch is pushed. CD remains off until the team's
GitHub/GCP identity is configured; there is no service-account key in this repo.

1. Create the GitHub environment `production`, restricted to `main`. Set
   environment reviewers only if the team wants manual approval on each release.
2. Configure Google Workload Identity Federation for this repository's GitHub OIDC
   identity, restricted to this repository, `main`, and the production environment.
   See [Google's auth action setup](https://github.com/google-github-actions/auth#setup).
3. Set these environment variables under `production`:

   | Variable | Value |
   | --- | --- |
   | `GCP_WORKLOAD_IDENTITY_PROVIDER` | Full `projects/…/locations/global/workloadIdentityPools/…/providers/…` resource |
   | `GCP_DEPLOY_SERVICE_ACCOUNT` | Service account email used by GitHub |
   | `GCP_BUILD_SERVICE_ACCOUNT` | Dedicated Cloud Build service account email |
   | `GCP_BUILD_SOURCE_BUCKET` | Existing bucket for tracked build source |
   | `GCP_PROJECT` | Default `atlas-513600` |
   | `GCP_REGION` | Default `us-east1`; Cloud Build and Artifact Registry region |
   | `IMAGE_REPOSITORY` | Default `atlas-images` |
   | `GKE_CLUSTER` | Default `atlas-dev-cluster` |
   | `GKE_LOCATION` | Default `us-east1` |
   | `GKE_NAMESPACE` | Default `atlas` |

4. Grant the federated deploy identity permission to submit/read Cloud Builds,
   upload build source to the build staging bucket, impersonate the chosen Cloud
   Build execution account where required, and obtain cluster credentials. Grant
   Kubernetes RBAC for reading/patching the four deployments, observing rollouts,
   and executing the readiness/preflight commands in their pods. The Cloud Build
   execution identity needs Artifact Registry write and Cloud Logging write.
   Keep database Secrets and existing application workload identities unchanged.
5. Set the **repository-level** Actions variable `CD_ENABLED=true`. It must be
   repository-level because the calling job evaluates it before entering the
   production environment.
6. Merge a green application PR to `main`. A merge produces the push event that
   runs CI and then deployment. Do not bypass CI by invoking deployment directly.
   To retry a failed deployment for the same main SHA, rerun its failed job.

The cluster and its four `atlas-*` deployments must already exist, as in MS3.
This pipeline does not provision a cluster, grant IAM, initialize databases or
apply schema migrations. Schema-changing releases need a separately reviewed
migration before rollout. A runner must be able to reach the cluster's API.

## Release behavior and limits

Cloud Build receives only a tracked-source archive of `src`, `shared` and
`.dockerignore`, so the OIDC credential file is never uploaded. Images are tagged
with the tested commit SHA; deployment verifies the successful build result and
uses its image **digests**. A queued run skips rollout if a newer main commit exists.
Deployment runs are serialized and are not canceled by newer pushes.

The script checks the existing deployments and refuses deployment while any user
has an active campaign. This is a preflight check, not a distributed maintenance
lock: use a quiet release window, especially for the single-owner harness. The
application's existing development admin header is used only inside the
coordinator pod; adapt this check when real authentication replaces development auth.

Only container images change. Database connections, Secrets, probes, service
accounts, resource limits, replica counts and PVCs are preserved. Each rollout
must complete before the next begins. Read-only nginx/API health checks follow;
on failure, the script attempts to restore previous images and waits for those
rollouts. `deployment-<SHA>` contains image mappings and rollout evidence. Rollback
is best effort; loss of cluster access or a forcibly terminated runner can require
manual recovery using `previous-images.tsv`.

This deploys the GKE frontend, not the separately hosted Cloud Run public frontend.
Updating the Cloud Run mirror remains a separate release step using the existing
`infra/cloud-run/deploy.sh`. End-to-end cloud inference, scaling evidence,
continuous training, model quality gates and model promotion are separate MS5 work.

## Coverage gaps

The coverage report includes all Python application packages and shared contracts
and persistence code, including modules not imported by tests; no application
modules are excluded to raise the percentage. The HTML report lists uncovered
lines per module, and `coverage.json` includes function-level details. Use those
artifacts and the generated `coverage-gaps.md` function/module inventory to assign
remaining test work. The Actions summary shows the overall coverage result.
Existing tests mock external LLM calls,
Kubernetes APIs and GCS; real cloud outages, IAM failures and live inference need
separate cloud verification. The 70% threshold is aggregate line coverage, not a
claim that every function or module reaches 70%.

## Local verification of this pipeline change

Validated against main commit `e07e378` on November 25, 2026:

- 694 existing backend tests passed with disposable PostgreSQL/MongoDB;
  92.73% line coverage (5,690 of 6,136 lines).
- 10 existing Docker integration tests passed, including real provisioning and k6 inspection.
- Seven existing frontend unit tests, TypeScript checks and the Vite production build passed.
- All four application images built; the isolated Compose stack became healthy;
  the existing HTTP smoke test completed a campaign and verified its report/history/events.
- Python lint, actionlint workflow validation and deployment shell syntax passed.
- Offline command simulations verified successful rollout, restoration after rollout
  failure, and rejection of active campaigns and invalid image digests.

The local verification used a separate Compose project and alternate host ports;
it did not modify the running development stack. A GitHub-hosted run and a live
GKE rollout still require pushing the change and configuring the deployment identity.
