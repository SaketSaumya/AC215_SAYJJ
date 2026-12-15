# Milestone 4 — Application Design and Development

ATLAS now checks complete user journeys across API calls alongside its existing performance experiments. Users can write the steps or ask ATLAS to draft them from a description and API document, review the plan, and inspect each step's result. MS4 also adds Google sign-in, automated builds and checks, and broader backend and frontend testing.

Start with the [application design](docs/ms4/application-design.md), or follow the [local walkthrough](docs/ms4/local-walkthrough.md) to run the application and create a test.

## Changes since MS3

| Area | Implemented behavior | Source and verification |
|---|---|---|
| User-flow testing | Ordered requests, response checks, saved values, secret inputs and per-step results | [Flow design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/user-flows.md); [real-service tests](docs/ms4/user-flow-test-report.md) |
| Flow drafting | Gemini drafts steps from an API document; users edit, trial and request repairs | [Flow Drafting agent](src/agents-service/atlas_agents/flow_drafting/); [editor](src/frontend/src/panels/flow/) |
| Target sources | Registry images, image archives, public Git builds and approved running endpoints; Git builds record the source commit, while endpoint tests leave the existing service running | [Target source handling](docs/ms4/application-design.md#target-source-handling); [provisioning](src/harness-service/atlas_harness/provisioning_worker/) |
| Endpoint management | Administrators manage the running-endpoint allowlist in ATLAS | [Admin routes](src/coordinator-service/atlas_coordinator/api/routers/admin.py) |
| Sign-in | Google token verification, server-side sessions and ownership checks; local development sign-in | [Sign-in verification](docs/ms4/sign-in-verification.md) |
| Interface | Notebook-style layout, animated ATLAS mascot, About page, appearance controls and responsive screens | [Frontend guide](src/frontend/README.md); [redesign PR #32](https://github.com/SaketSaumya/AC215_SAYJJ/pull/32) |
| Public availability monitoring | Deployed homepage and `/readyz` checks every five minutes, validating HTTP status and content, with email policies for sustained failures and recovery | [Monitoring setup and installed resources](infra/monitoring/README.md); [setup script](scripts/cloud_uptime.py) |
| CI | Push/PR builds, Python and frontend lint, TypeScript checks, coverage, browser tests and a real-k6 HTTP campaign | [Workflow](.github/workflows/ci.yml); [CI guide](docs/ci-cd.md); [verified CI/CD run](docs/ms4/ci-cd-verification.md) |
| Deployment diagnostics and recovery | Structured release events, bounded retries for transient read errors, scoped failure diagnostics and verification of restored images after rollback | [Deployment recovery guide](docs/ci-cd.md#deployment-logs-retries-and-recovery); [release tests](scripts/tests/test_ci_deployment.py) |
| Backend/API tests | Service and API tests plus a three-service integration scenario | [Backend report](docs/ms4/backend-test-report.md) |
| Frontend/system tests | Component tests, real-Coordinator integration and browser system tests, required by the CI deployment gate | [Frontend test report](docs/ms4/frontend-test-report.md) |

## Run locally

Install Docker with Compose v2 and start Docker Desktop. From the repository root:

```bash
ATLAS_REQUEST_UNDERSTANDING=rules ATLAS_PLANNING=rules \
ATLAS_PROVISIONING=template ATLAS_ANALYSIS=rules ATLAS_STUB_SERVICES= \
./scripts/start_local.sh
```

This starts ATLAS without a model key. Rules and templates make the agent path deterministic; the Harness still deploys targets and runs real k6 workloads. The script prepares the Docker network, builds images, runs database migrations and waits for service health.

| Component | Local address |
|---|---|
| Frontend and proxied API | `http://localhost:3000` |
| Coordinator Swagger reference | `http://localhost:9000/docs` |
| Agents internal API | `http://localhost:9100` |
| Harness internal API | `http://localhost:9200` |

Local development sign-in uses `dev@atlas.local` and any password. The [walkthrough](docs/ms4/local-walkthrough.md) gives the next steps and Gemini configuration. The public deployment uses Google sign-in, as recorded in the [sign-in verification](docs/ms4/sign-in-verification.md).

## Application design

The [MS4 design document](docs/ms4/application-design.md) covers original mockups, the implemented screen flow, service architecture, data flow, a runtime sequence, API contracts and code organization. The existing [detailed design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/README.md) remains available for component-level decisions.

## Tests and CI

Run the backend suite from the repository root with Python 3.12 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-backend-test.txt
bash scripts/test_backend.sh
```

Reports are written under `backend-test-results/`. The [backend report](docs/ms4/backend-test-report.md) describes optional disposable-database and Docker tests. CI supplies test databases and executes container checks separately.

The latest archived CI/CD evidence, published in [PR #33](https://github.com/SaketSaumya/AC215_SAYJJ/pull/33), records [run 47203991886](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886) against commit `1a6171f` on December 3, 2026. **1,001 tests passed: 974 backend, 17 frontend and 10 Docker tests**, alongside a successful HTTP smoke campaign. Backend coverage was **93.75% for lines** and **91.40% combined line/branch**. The [verification report](docs/ms4/ci-cd-verification.md) links the test results, coverage and deployment checks; the [complete archive](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/cicd%20test%20run%20evidence/README.md) preserves the original artifacts and logs.

The earlier backend report records 844 passes and 88.98% combined coverage for its December 2 local default run. Unified CI enforces at least **70% overall backend coverage** and **50% for each service and API package**. MS4 requires at least 50% API/backend coverage.

The merged [frontend test report](docs/ms4/frontend-test-report.md) records **55 unit/component/screen tests**, 17 older logic tests, 15 integration passes with one expected failure, and five browser tests. Its measured frontend line coverage is **62.86%**. The report includes reproduction commands and describes the browser evidence. CI browser tests use controlled agent/Harness responses; the reported local browser campaign uses real k6. All three new frontend suites are prerequisites of the aggregate CI gate and deployment.

The [CI guide](docs/ci-cd.md) explains job boundaries and downloadable `backend-reports`, `frontend-reports` and `container-reports`. The recorded release also built and deployed all four application images to GKE; independent checks confirmed ready replicas and exact image-digest matches. This is separate from the local browser walkthrough and the frontend tests in PR #30. MS4 local setup and CI are reproducible independently of deployment credentials.

The current pipeline also enforces frontend ESLint and runs a real-service HTTP campaign with rules/template agents, disposable databases, QuickPizza and k6. The separate browser suite checks the UI with controlled agent/Harness responses. An opt-in live Gemini workflow is documented in the CI guide. The archived December 3 run above retains the results and configuration of its recorded commit.

Merged [PR #36](https://github.com/SaketSaumya/AC215_SAYJJ/pull/36) extends the GKE release path with timestamped deployment events, bounded retries for transient read failures, failure diagnostics and a separate rollback time budget. Recovery restores saved images and verifies image identity, readiness and frontend health. Release-script tests exercise retries, ambiguous writes, diagnostics, recovery outcomes and deadlines using a fake Kubernetes CLI. The [deployment guide](docs/ci-cd.md#deployment-logs-retries-and-recovery) describes the procedure and generated artifacts.

Public availability checks run independently of releases. The homepage and `/readyz` monitoring resources were installed on December 3; their configuration and resource IDs are recorded in the [monitoring guide](infra/monitoring/README.md). They make HTTPS requests every five minutes and configure email notifications when at least two USA checker locations fail for five minutes, and when an incident recovers.

## Running-system evidence

- [Local walkthrough](docs/ms4/local-walkthrough.md): setup, current UI screenshots and a verified four-step QuickPizza journey on December 3, 2026 (one user, one journey, four successful steps; real k6).
- [Real-service flow report](docs/ms4/user-flow-test-report.md): five services, per-step outcomes and regression checks.
- [Google sign-in verification](docs/ms4/sign-in-verification.md): authentication tests, browser sign-in and a signed-in campaign.
- [Backend/API report](docs/ms4/backend-test-report.md): test strategy, coverage and reproduction commands.
- [CI/CD verification](docs/ms4/ci-cd-verification.md): December 3 test results, coverage and successful GKE release; [full evidence archive](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/cicd%20test%20run%20evidence/README.md).
- [Frontend test report](docs/ms4/frontend-test-report.md): component, integration and browser results from merged PR #30.

## Submission layout

The root [README](README.md) links here. Design, reports and evidence are under `docs/ms4/`; service READMEs remain next to their code. The course submission uses a Git branch named `milestone4` containing the selected application and documentation commit. Submit its full commit SHA on Canvas. See the [official requirements](https://harvard-iacs.github.io/2026-AC215/milestone4/).
