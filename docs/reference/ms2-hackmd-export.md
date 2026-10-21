# APCOMP215 MS2 Documentation

**Contents**
1. [Scope and Requirement Coverage](#1-scope-and-requirement-coverage)
2. [System Design](#2-system-design)
3. [Environment Setup and Reproduction](#3-environment-setup-and-reproduction)
4. [End-to-End Verification](#4-end-to-end-verification)
5. [Application Mock-up and Working Skeleton](#5-application-mock-up-and-working-skeleton)
6. [Technical Decisions, Limitations, and Next Steps](#6-technical-decisions-limitations-and-next-steps)
7. [Team Contributions](#7-team-contributions)

## 1. Scope and Requirement Coverage

ATLAS is an agent-assisted performance testing platform. For MS2, the implementation covers campaign configuration, experiment planning, target provisioning, load execution, and result analysis, with a web interface connected to backend APIs.

| MS2 requirement | Current coverage |
|---|---|
| Reproducible environments | Python services use `uv` with lockfiles; the frontend uses npm with a lockfile. |
| Containerized pipeline | Dockerfiles and Docker Compose configuration are provided. `scripts/start_local.sh` provides a single-command startup entry point. |
| Data management and version tracking | PostgreSQL stores campaign state, MongoDB stores experiment evidence, and uploaded image archives receive SHA-256 hashes. Per-container data version documentation remains incomplete. |
| Application mock-up and working skeleton | UI design assets and frontend/backend integration are present. Runtime screenshots and interaction evidence still need to be included. |
| End-to-end verification | The planning-to-execution demo has run successfully. A full-stack smoke-test script is available; full-stack execution evidence remains to be documented. |
| Initial RAG workflow | Chunking, embedding, and vector retrieval are not implemented. This remains a requirement gap unless an alternative scope is agreed with the TF. |

The following sections describe the system design, reproduction steps, verification evidence, and remaining limitations.




## 2. System Design

ATLAS separates experiment reasoning from execution control. Users provide a testing objective, workload, and constraints; agents propose plans and interpret results, while the Coordinator and Harness control validation, authorization, execution, and cleanup.

The MS2 implementation runs locally using Docker Compose and supports Docker-image targets with single-endpoint HTTP workloads.

### 2.1 Architecture

```mermaid
flowchart TB
    UI["Frontend<br/>React + TypeScript"] --> C["Coordinator<br/>Campaign lifecycle and public API"]

    C --> A["Agents Service<br/>Understanding · Planning · Provisioning · Analysis"]
    C --> H["Harness Service<br/>Validation · Policy · Deployment · Execution · Processing"]

    C --> PG[("PostgreSQL<br/>Campaign state")]
    C --> M[("MongoDB<br/>Experiment evidence and history")]
    A -->|"Read-only analysis history"| M

    H --> D["Docker targets and k6 containers"]
    H --> F["Local runtime artifacts<br/>Metrics · Logs · Execution records"]
```

The application contains four services: frontend, coordinator-service, agents-service, and harness-service. Python services use FastAPI and shared Pydantic contracts. Agents do not invoke one another directly; the Coordinator manages their calls and passes results between stages.

### 2.2 Component Responsibilities

| Component | Responsibility |
|---|---|
| Frontend | Collect requests, display clarification and approval steps, monitor campaigns, and present results. |
| Coordinator | Maintain campaign state, coordinate service calls, track budgets, handle stops and retries, and assemble reports. |
| Request Understanding Agent | Convert user intent and structured input into a campaign specification, or return clarification questions or an unsupported result. |
| Experiment Planning Agent | Propose the next experiment using the campaign specification, remaining budget, and previous evidence. Apply deterministic checks and a planner–critic–reviser loop with at most two revisions. |
| Provisioning Agent | Generate a Docker Compose proposal for the target service. Deployment is performed separately by the Harness. |
| Result Analysis Agent | Interpret processed evidence and campaign history, returning findings, hypotheses, recommendations, and uncertainties. |
| Request and Policy Validators | Validate campaign inputs and check proposed experiments against approved limits, remaining budgets, and local execution availability. |
| Provisioning Worker | Validate deployment proposals, start target containers, check readiness, and remove owned resources. |
| Experiment Executor | Run k6 against a ready, authorized target; manage submission, status, cancellation, and results using persistent local execution records. |
| Result Processor | Exclude warm-up HTTP samples, calculate measurement metrics, assess evidence quality, and evaluate configured SLOs. |

Agent implementations are configurable. Understanding supports Gemini or rules, planning and analysis support Gemini or rules, and provisioning supports Gemini or templates. The Compose defaults use rule-based planning and analysis; Gemini planning must be enabled explicitly.

### 2.3 Campaign Workflow
![WhatsApp Image 2026-10-13 at 15.52.26](https://hackmd.io/_uploads/rk19pWnsfl.jpg)

1. **Understand and validate:** Resolve the request, ask for missing information, and validate the campaign specification.
2. **Obtain approval:** Wait for the user to approve the validated specification.
3. **Prepare in parallel:**
   - Planning branch: propose an experiment and obtain a policy decision.
   - Provisioning branch: generate and validate a deployment proposal, deploy the target, and check readiness.
4. **Execute:** Start k6 only after the experiment is authorized and the target is ready.
5. **Clean up and process:** Remove the target and convert execution artifacts into structured evidence.
6. **Analyze and evaluate:** Generate feedback, update budgets, and determine whether another experiment is needed.
7. **Report:** Produce a final report when the campaign finishes, fails, or is cancelled.

Policy decisions may approve, reject, or defer execution. The Coordinator handles the corresponding execution, replanning, or waiting behavior.

### 2.4 Data Contracts and Storage

Shared Pydantic models in `shared/contracts/atlas_contracts/` define service inputs and outputs.

| Contract | Main contents |
|---|---|
| `CampaignSpec` | Target, objective, SLOs, HTTP workload, and budget/execution limits. |
| `PlanningContext` | Campaign specification, iteration, remaining budget, and experiment history. |
| `ExperimentSpec` | Constant-arrival-rate load profile, warm-up and measurement durations, VU limits, and hypothesis. |
| `PlanningResult` | Experiment proposal, stop decision, or planning failure. |
| `ExecutionInput` | Campaign, experiment, and run identities, specifications, and deployment details. |

PostgreSQL stores campaign state. The Coordinator also writes experiment and evidence documents to MongoDB for history retrieval. The Harness retains scripts, raw metrics, logs, and local execution records under the runtime artifact directory.

Execution status, evidence quality, and SLO outcomes are evaluated separately. A completed run does not automatically imply valid measurements or a passing SLO. Warm-up and measurement both consume runtime budget, while measurement HTTP metrics exclude warm-up.

## 3. Environment Setup and Reproduction

### 3.1 Environment

ATLAS runs locally using Docker Compose. The stack includes four application services, PostgreSQL, MongoDB, and a one-shot database migration container.

Required tools:

- Git and Docker Desktop, or Docker Engine with Compose 2.24.0 or newer.
- Python 3 for the end-to-end smoke-test script.
- Internet access for dependency downloads, container images, and Gemini calls.

Python application containers use Python 3.12 with `pyproject.toml` and `uv.lock`. The frontend uses Node.js 22 and `package-lock.json` during its build. Host-side uv and Node.js are only needed for local development.

### 3.2 Configuration

Check out the submitted commit and run commands from the repository root:

```bash
git clone <repository-url>
cd AC215_SAYJJ
git checkout <submitted-commit-hash>
cp infra/compose/.env.example infra/compose/.env
```

The default configuration uses Gemini provisioning, rule-based planning and analysis, and automatic Gemini/rules selection for request understanding.

Place the Gemini credential in `../secrets/atlas.env`, outside the repository:

```dotenv
GEMINI_API_KEY=<your-api-key>
```

For execution without Gemini calls, set the following in `infra/compose/.env`:

```dotenv
ATLAS_REQUEST_UNDERSTANDING=rules
ATLAS_PLANNING=rules
ATLAS_PROVISIONING=template
ATLAS_ANALYSIS=rules
ATLAS_STUB_SERVICES=
```

These settings retain real Docker deployment and k6 execution. Set `ATLAS_PLANNING=gemini` to reproduce model-based planning with a valid API key.

### 3.3 Build and Start

```bash
./scripts/start_local.sh
```

The script creates the shared Docker network, prepares the artifact directory, builds application images, and starts the services with readiness checks. Database migrations run before the Coordinator starts.

Open:

- Application: http://localhost:3000
- API documentation: http://localhost:9000/docs

The stack uses host ports `3000`, `9000`, `9100`, `9200`, `15432`, and `27017`. The Harness accesses the host Docker Engine through `/var/run/docker.sock`.

Check service status and active agent modes:

```bash
docker compose --env-file infra/compose/.env \
  -f infra/compose/docker-compose.yml ps -a

curl -fsS http://localhost:3000/readyz
curl -fsS http://localhost:9100/readyz
```

The migration container should exit successfully; the remaining services should stay running. The readiness responses identify stubbed services and active agent modes.

### 3.4 Reproduce the Sample Workflow

With the stack running:

```bash
python3 scripts/smoke_e2e.py
```

The script creates and approves a QuickPizza capacity campaign through the frontend proxy, waits for completion, and checks the report, experiment history, and event log. Successful verification ends with `OK`.

PostgreSQL and MongoDB retain application data in named volumes. Execution records, scripts, metrics, and logs remain in `runtime-artifacts/`.

Stop the stack without deleting stored data:

```bash
docker compose --env-file infra/compose/.env \
  -f infra/compose/docker-compose.yml down
```

Section 4 records the actual verification logs and sample input/output. Detailed development and troubleshooting instructions are available in [the user manual](user-manual.md).

## 4. End-to-End Verification

### 4.1 Scope and Sample Input

The verification follows one campaign through the complete backend workflow:

```text
Frontend proxy → Coordinator → Planning and Provisioning
    → Policy authorization → k6 execution → Cleanup
    → Evidence processing → Analysis → Report
```

The smoke test uses QuickPizza (`ghcr.io/grafana/quickpizza-local:latest`, port `3333`) and sends `POST /api/pizza` requests to estimate capacity under p95 latency below 300 ms and error rate below 1%.

Keep `ATLAS_STUB_SERVICES` empty to use real services. Record the active agent modes because a rule-based run does not verify Gemini integration.

### 4.2 Run the Verification

After starting the stack, run from the repository root:

```bash
mkdir -p runtime-artifacts/ms2-verification

git rev-parse HEAD \
  > runtime-artifacts/ms2-verification/commit.txt

curl -fsS http://localhost:9100/readyz \
  > runtime-artifacts/ms2-verification/agent-modes.json

python3 scripts/smoke_e2e.py \
  > runtime-artifacts/ms2-verification/smoke.log 2>&1
```

The script creates and approves a campaign through port `3000`, waits for completion, and checks:

- Frontend and API accessibility.
- Campaign validation, approval, and completion.
- Availability of the final report, experiment history, and event log.

Successful verification ends with `OK`. This checks the HTTP workflow through the frontend proxy; browser interaction is covered in Section 5.

### 4.3 Verify Persistence

After the campaign completes, restart the Coordinator:

```bash
docker compose --env-file infra/compose/.env \
  -f infra/compose/docker-compose.yml restart coordinator
```

Wait until `http://localhost:3000/readyz` responds successfully, then check the same campaign:

```bash
python3 scripts/smoke_e2e.py --check <campaign-id> \
  > runtime-artifacts/ms2-verification/persistence.log 2>&1
```

This verifies that its campaign record, report, history, and events remain accessible after restart.

### 4.4 Results and Evidence
Add screenshots here

## 5. Application Mock-up and Working Skeleton
Add wireframe here

## 6. Technical Decisions, Limitations, and Next Steps

### 6.1 Technical Decisions

- **Separate reasoning from control.** Agents propose experiments and interpret evidence; the deterministic Coordinator and Harness manage authorization and execution.
- **Prepare in parallel.** Planning and policy checks run alongside target provisioning. Execution starts only when the experiment is authorized and the target is ready.
- **Use Docker Compose for MS2.** Targets and k6 run locally; Kubernetes/GKE deployment is deferred.
- **Separate workflow state from evidence.** PostgreSQL stores campaign state, while MongoDB stores experiment documents and planning history.
- **Review plans before returning them.** The Planning Agent combines deterministic checks with a planner–critic–reviser loop, allowing at most two revisions.

### 6.2 Current Limitations

- V1 supports a single HTTP request definition at a constant arrival rate. Ramping profiles, endpoint mixes, and planner-driven service configuration changes are deferred.
- The local Executor permits one owner of its persistent registry and is not a distributed job queue.
- The rules planner may repeatedly propose the same load after PARTIAL measurements. It uses VALID evidence for capacity bounds but does not act on free-text analysis recommendations.
- RAG is optional in the project design and is not implemented. Real sign-in and Kubernetes deployment are outside the current MS2 implementation.

### 6.3 Next Steps

The immediate planning issue is to define bounded retries for repeated PARTIAL results, followed by another feasible load or an explained stop decision. The retry limit and selection strategy remain open team decisions.

This change must preserve the distinction between incomplete load delivery and service failure: a PARTIAL run does not establish a capacity upper bound. Verification should include planner tests and an end-to-end campaign showing that unchanged retries cannot consume the entire remaining budget.

Longer-term extensions documented in the design include Kubernetes/GKE deployment and optional knowledge retrieval. These are future directions, not completed MS2 features.


## 7. Team Contributions

| Team Member | Primary Responsibilities |
|---|---|
| Saumya | Repository initialization, data flow and database setup, Coordinator |
| Jiaqing | Request Understanding Agent, Request Validator |
| Akul | Provisioning Agent, Provisioning Worker |
| Jiayu | Experiment Planning Agent, Experiment Executor |
| Yuanke | Result Analysis Agent, Result Processor, Policy Validator |

Each member owns the components listed above. All team members are
responsible for understanding the overall architecture and end-to-end workflow.