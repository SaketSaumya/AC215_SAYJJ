# MS4 application design

ATLAS lets users describe a test, review its scope, approve execution and inspect the evidence. MS4 adds multi-step journeys, AI-assisted flow drafting, target sources, endpoint administration and Google sign-in.

## Interface and user flow

The original mockups establish the New Test and Results screens:

| New Test | Description-based setup | Results |
|---|---|---|
| ![Original New Test mockup](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/latex/figures/ui/new-test.jpg) | ![Original description mockup](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/latex/figures/ui/new-test-describe.jpg) | ![Original Results mockup](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/latex/figures/ui/results.jpg) |

The desktop application uses a shared navigation shell, session context, typed API client and loading/error/empty components.

| Screen | User action and feedback |
|---|---|
| Sign in | Development sign-in locally; Google popup and server-side session in the Google deployment |
| Services / History | Browse owned campaigns and reopen live or completed tests |
| New Test | Select a target source, choose performance testing or a user flow, and review settings |
| Flow editor | Write or draft steps; set inputs, checks, saved values and run size |
| Test plan | Inspect the normalized specification and limits before approval |
| Live Run | Follow status and events, inspect progress and request stop |
| Results | Read reports, evidence and per-step verdicts |
| Administration | Manage approved running endpoints and administrator operations |

```mermaid
flowchart LR
    S[Sign in] --> H[Services and History]
    H --> N[New Test: target and objective]
    N --> F[Describe or edit flow]
    F --> P[Review validated plan]
    P -->|approve| L[Live Run]
    L --> R[Results]
    R --> H
    F -->|trial and repair| F
```

Follow the [local walkthrough](local-walkthrough.md) to use these screens. [Flow design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/user-flows.md) explains drafting, validation and trial/repair controls.

The screenshots below come from a new local walkthrough at application source `d56ead0`, including the [interface redesign](https://github.com/SaketSaumya/AC215_SAYJJ/pull/32). They show the notebook-style layout and ATLAS mascot during plan review and after a successful four-step QuickPizza journey. The interface also includes an About page and appearance controls.

| Review the plan | Inspect the result |
|---|---|
| ![Implemented flow review screen](images/local-flow-plan.png) | ![Implemented flow result screen](images/local-flow-results.png) |

### Target source handling

The New Test screen accepts a registry image, an uploaded image archive, a public Git repository or an approved running endpoint. These choices feed the same validation, approval and results flow.

For a Git source, Request Understanding normalizes the request to a `docker_image` target with a Git URL and ref. The local provisioning worker checks the allowed host, clones the repository over HTTPS, requires a top-level Dockerfile and builds a deployment-specific image. It records the resolved source commit and removes the checkout after the build. Kubernetes deployments use a previously built registry image. See [Git repository targets](../../src/harness-service/atlas_harness/provisioning_worker/README.md#git-repository-targets).

For a running endpoint, ATLAS checks the administrator-managed allowlist and probes the health path before registering the target as READY. Execution checks the allowlist again before running k6. Cleanup removes ATLAS's registration and leaves the existing service running. Administrators manage approved endpoints through the application. See [running endpoints](../../src/harness-service/atlas_harness/provisioning_worker/README.md#running-endpoints).

## Solution architecture

```mermaid
flowchart TB
    U[Browser: React and TypeScript] --> F[nginx frontend]
    F --> C[Coordinator: API and workflow]
    C --> A[Agents: request, planning, provisioning, analysis, flow drafting]
    A --> G[Gemini when enabled]
    C --> H[Harness: validators, provisioning, k6, processing]
    H --> T[Target service and load generator]
    C --> P[(PostgreSQL: state, sessions, events)]
    C --> M[(MongoDB: evidence and reports)]
    M -->|read-only history| A
    H --> V[(Runtime volume / GCS on Kubernetes)]
```

The Coordinator owns state transitions and persistence, calling Agents and Harness over internal HTTP. Agents propose or interpret; deterministic validation and execution remain in the Harness. Local development uses Compose. Kubernetes/GCS are selectable cloud backends, with Cloud Run providing the public gateway.

## Technical architecture and code organization

| Layer | Technology and responsibility | Code |
|---|---|---|
| Frontend | React 19, TypeScript, Vite, nginx; screens, panels, polling and session context | `src/frontend/src/` |
| API and orchestration | FastAPI, Pydantic, HTTP clients, workflow state and store adapters | `src/coordinator-service/atlas_coordinator/` |
| Model-facing components | Gemini adapters, structured-output checks, flow drafting, rule/template modes | `src/agents-service/atlas_agents/` |
| Experiment backend | Validation, target lifecycle, k6 and deterministic evidence processing | `src/harness-service/atlas_harness/` |
| Shared boundaries | Typed messages, migrations and document stores; artifact I/O is implemented in the Harness | `shared/contracts/`, `shared/persistence/`, `src/harness-service/atlas_harness/executor/k6/k8s_runtime.py` |
| Data science | Dataset generation, LoRA training, evaluation, serving and Vertex pipeline | `ml/request-extraction/` |
| Runtime and CI | Compose, Kubernetes, validation and release automation | `infra/`, `.github/workflows/`, `scripts/` |

Typed contracts separate service interfaces. Runtime adapters select local or Kubernetes execution. The frontend API client centralizes errors and session handling; panels and hooks separate screen behavior from HTTP details. ML experiments remain separate from application execution.

## End-to-end data flow

```mermaid
flowchart LR
    I[Description, target and API document] --> D[Document parsing and flow drafting]
    D --> E[User reviews and edits]
    E --> C[Campaign API]
    C --> V[Request and policy checks]
    V --> X[Provision target and execute k6]
    X --> O[Raw metrics and logs]
    O --> R[Processor: quality and per-step verdict]
    R --> S[Coordinator persists evidence and report]
    S --> UI[Frontend polls API and displays results]
```

For drafting, OpenAPI/Swagger documents are condensed into operation descriptions. The Flow Drafting agent returns a `UserFlow`; code checks its structure and documented operations before review. Input values are omitted from model requests.

A flow uses a fixed number of users and journeys. Steps can save response values, check statuses/JSON fields and impose latency limits. The Processor calculates completion counts, per-step results and failure reasons. Capacity campaigns additionally use iterative planning and analysis; the [flow design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/user-flows.md#how-it-runs) explains the fixed-run path.

## Sequence: review and execute a user flow

```mermaid
sequenceDiagram
    actor User
    participant UI as Frontend
    participant C as Coordinator
    participant A as Flow Drafting
    participant H as Harness
    participant K as k6 and target
    participant DB as Databases
    opt AI-assisted draft
        User->>UI: Description and API document
        UI->>C: POST /api/v1/flows/draft
        C->>A: Description, document, input names
        A-->>C: Checked draft and notes
        C-->>UI: Editable draft
    end
    User->>UI: Review steps and run size
    UI->>C: POST /api/v1/campaigns
    C->>H: Validate request
    C->>DB: Save specification
    User->>UI: Approve
    UI->>C: POST /campaigns/{id}/approve
    C->>H: Policy check and target preparation
    C->>H: Execute flow
    H->>K: Run ordered requests
    K-->>H: Metrics and logs
    C->>H: Clean up target
    C->>H: Process evidence
    H-->>C: Per-step outcomes and verdict
    C->>DB: Save results and report
    UI->>C: GET status, events and report
    C-->>UI: Progress and saved results
```

The Coordinator schedules lifecycle transitions. A flow's finding comes from deterministic per-step evidence; no analysis-model call is needed to decide whether its assertions passed.

## API contract summary

Paths are relative to `/api/v1`. Local Swagger is at `http://localhost:9000/docs`.

| Method and route | Input | Output / use |
|---|---|---|
| `GET /auth/config`, `GET /me` | Session | Sign-in mode and identity |
| `POST /auth/google` | Google credential and browser nonce | Session cookie and user |
| `POST /auth/logout` | Session | End session, HTTP 204 |
| `POST /flows/draft` | Description, API document, input names; optional prior flow/failure | Flow and review notes |
| `POST /campaigns` | Target, intent/specification | Campaign detail, HTTP 202 |
| `POST /campaigns/{id}/approve` | `spec_version` | Updated campaign |
| `POST /campaigns/{id}/stop` | Reason | Updated campaign, HTTP 202 |
| `GET /campaigns/{id}` | ID | State, specification and progress |
| `GET /campaigns/{id}/events` | ID, optional cursor | Event page |
| `GET /campaigns/{id}/experiments` | ID | Runs and evidence |
| `GET /campaigns/{id}/report` | ID | Report and flow results |
| `GET/POST/DELETE /admin/endpoints` | Administrator; endpoint data for writes | Allowlist management |

Pydantic models and OpenAPI define the full shapes. Routes live in `atlas_coordinator/api/routers/`; callers live in `src/frontend/src/api/`. See [API design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/api.md) and [API reference](../ms3/api.md).

## Authentication and data handling

Local development sign-in supports the no-key walkthrough. Google mode verifies tokens on the backend, creates server-side sessions, checks ownership and derives roles from server configuration. Development identity headers are cleared by nginx and ignored in Google mode. [Sign-in verification](sign-in-verification.md) records token, session, origin and access-policy checks.

Flow secrets are masked in API views and reports, excluded from model prompts, and supplied to k6 during execution. Metrics use path templates rather than full URLs to avoid recording filled-in secrets. The [real-service report](user-flow-test-report.md#findings) records the regression checks.

## Verification

### Public availability monitoring

The [monitoring setup](../../infra/monitoring/README.md) installs Cloud Monitoring HTTPS checks for the public homepage and `/readyz`; both checks and their alert policies were created on December 3. Checks run outside the application every five minutes, so monitoring continues when the frontend is unavailable. They validate response status and content, with email policies for sustained failures from at least two USA checker locations and incident recovery. The setup script uses the installer's gcloud identity and configures the recipient at runtime; the application needs no SMTP credentials. The guide records resource IDs and the procedure for verifying notifications.

### Release diagnostics and recovery

The merged GKE deployment changes record structured phase/attempt outcomes and scoped Kubernetes diagnostics. Read-only operations retry recognized transient failures with bounded backoff; failed rollouts trigger recovery of the saved images under a separate timeout budget. Recovery verifies the restored image identity, workload readiness and frontend response/authentication configuration. The [release guide](../ci-cd.md#deployment-logs-retries-and-recovery) describes the artifacts and operator workflow, and [release tests](../../scripts/tests/test_ci_deployment.py) exercise the failure and recovery paths with a fake Kubernetes CLI.

The [backend report](backend-test-report.md) covers service/API tests and the three-service scenario. The [CI guide](../ci-cd.md) explains disposable databases, coverage gates, builds and HTTP smoke tests. The merged [frontend test report](frontend-test-report.md) records 55 unit/component/screen tests with 62.86% line coverage, real-Coordinator integration and Playwright system tests. These frontend suites are required by the CI deployment gate. Actual service journeys are recorded in [user-flow-test-report.md](user-flow-test-report.md).

The December 3 [CI/CD verification](ci-cd-verification.md), archived in PR #33, records 1,001 passing tests and backend coverage of 93.75% for lines and 91.40% for lines plus branches at commit `1a6171f`. It also records a successful four-service GKE release with image digests matched against Cloud Build. The [complete evidence bundle](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/cicd%20test%20run%20evidence/README.md) retains original reports and logs. The local walkthrough above separately verifies the redesigned UI through a real-k6 journey and saved-report readback.
