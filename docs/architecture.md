# ATLAS System Architecture

The team's architecture: the team's design document of 2026-10-12 and the workflow diagram of 2026-10-13 ([reference/ATLAS_Workflow_Parallel.webp](reference/ATLAS_Workflow_Parallel.webp)), which supersedes the earlier [workflow PDF](reference/ATLAS_Complete_Workflow.pdf). The detailed design is in [design/](design/README.md): the workflow, contracts, database, API, Coordinator, execution, agents, data flow, user flows and conventions. The reasons for each choice are in [design/decisions.md](design/decisions.md), and open questions are in [design/open-issues.md](design/open-issues.md). Each owner adds a low-level design using [design/lld/TEMPLATE.md](design/lld/TEMPLATE.md).

## 1. Request contract

The user specifies **what** to investigate and the constraints; ATLAS determines **how**.

- **Hybrid input.** Natural-language intent plus a structured, possibly partial campaign specification (JSON). Structured values take precedence over natural language.
- **User settings win.** Anything the user specifies, including the service configuration (CPU, memory, replicas, port), is kept as given if it is within the platform limits. Agents decide only what the user left open.

| Section | Contents |
|---|---|
| Target | `docker_image` (ATLAS deploys it with Docker Compose; port required) or `endpoint` (already running; authorized and probed by the Request Validator). A `docker_image` comes from a registry `image`, an uploaded image tar (`upload`) or a public Git repository (`git: {url, ref}`), which Provisioning clones and builds from its top-level Dockerfile on the local Docker Engine. The type `git_repo` itself stays `UNSUPPORTED`: Request Understanding converts it to a `docker_image` with `git` |
| Objective | `CHARACTERIZATION` (workload, duration, metrics), `CAPACITY` (SLOs, precision), `DIAGNOSIS` (description, hypotheses) |
| Workload | One request shape (method, path, headers, body) and, for characterization, a fixed `target_rps` |
| Campaigns | One request can ask for several campaigns (one `CampaignSpec` each), sharing one target and one total budget |
| Constraints | **Budget:** max experiments, max total runtime, max cost, max model tokens. **Execution:** max requests per second, max concurrency, max experiment duration. **Environment:** CPU, memory and replica bounds for the service |

## 2. Components

```mermaid
flowchart TB
    C["ATLAS Coordinator<br/>deterministic, stateful"]
    subgraph Agents["Four reasoning agents"]
        RU["Request Understanding"]
        PL["Experiment Planning<br/>planner, critic, reviser"]
        PA["Provisioning"]
        AN["Result Analysis"]
    end
    subgraph Tools["Shared tool layer (read-only)"]
        KR["Knowledge retrieval (optional)<br/>docs, API specs, runbooks (RAG)"]
        EV["Experiment evidence<br/>PostgreSQL views"]
        CT["Computation<br/>optimization, statistics, comparisons"]
        IT["Infrastructure (inspect only)<br/>image metadata, cluster capacity"]
    end
    subgraph Harness["ATLAS Harness (deterministic)"]
        RV["Request Validator"]
        PV["Policy Validator"]
        DV["Manifest validation<br/>(owner TBD)"]
        PW["Provisioning Worker"]
        EX["Experiment Executor<br/>k6 Jobs"]
        RP["Result Processor"]
    end
    K8S["Kubernetes namespace<br/>kind / GKE"]
    C <--> Agents
    Agents --> Tools
    C -- "privileged operations" --> Harness
    PW --> K8S
    EX --> K8S
```

Design rules:

- Agents handle semantic understanding, reasoning and planning; the Harness handles deterministic validation, authorization and execution.
- Agents never communicate directly; the Coordinator orchestrates every invocation and exchange.
- Agents may use only read-only, restricted tools. Privileged or state-changing operations (deploying, running load, deleting) go through the Coordinator and the Harness.
- The Coordinator owns campaign state; Harness components own their operation state. Both persist their transitions.

### ATLAS Coordinator (Saumya)

A deterministic, stateful workflow orchestrator that owns the campaign lifecycle and every transition. It builds the context for each component, persists campaign state in PostgreSQL, runs the deterministic Stop Evaluator after every round and produces the final report. Campaign steps are leased so they survive restarts and scale to several replicas. A separate Supervisor enforces stop requests, the kill switch, deadlines and cleanup ([design/coordinator.md](design/coordinator.md)). Language: Python.

### Reasoning agents

Stack: Python; Gemini on Vertex AI as the model; Google ADK as the framework (the team's pseudocode maps onto it); Pydantic for structured I/O; native Python tools (MCP optional) ([design/agents.md](design/agents.md)).

| Agent | Owner | Input → output | Role |
|---|---|---|---|
| Request Understanding | Jiaqing (Remi) | `CampaignRequest` → `RequestUnderstandingResult` | Turns a possibly incomplete hybrid request into a complete `CampaignSpec`. Only extracts; never invents, validates or authorizes. Keeps a draft across up to 3 rounds. `RESOLVED`, `INCOMPLETE`, `UNSUPPORTED` |
| Experiment Planning | Lareina (Jiayu) | `PlanningContext` → `PlanningResult` | Designs the workload and experiment from the objective, evidence and constraints: one `ExperimentSpec` per round, in parallel with provisioning. Planner, critic and reviser loop. May request a CPU or memory change for later rounds. `PROPOSE`, `STOP`, `FAILED` |
| Provisioning | Akul | `ProvisioningContext` → `ProvisioningResult` | Generates Kubernetes Deployment and Service YAML for the approved image and the campaign's current CPU and memory configuration, in parallel with planning. `PROPOSE`, `INCOMPLETE`, `FAILED` |
| Result Analysis | Yuanke | `AnalysisContext` → `AnalysisResult` | Interprets evidence and retrieves past experiments read-only; returns findings, hypotheses (never confirmed) and recommendations for the next round; never decides SLO pass or fail |

### ATLAS Harness

A deterministic subsystem that validates, executes, monitors and processes experiments under explicit safety and resource constraints. Language: Python.

| Component | Owner | Input → output | Responsibilities |
|---|---|---|---|
| Request Validator | Jiaqing (Remi) | `CampaignSpec` → `CampaignValidationResult` | Schema, scope and authorization (`ACCEPTED`, `BLOCKED`, `REJECTED`); fills unset service fields with defaults |
| Policy Validator | Yuanke | `PolicyCheckInput` → `PolicyDecision` | Validates and authorizes the experiment: workload limits, remaining budget, platform policy, concurrency. Atomic reservation (runtime, generator, run slot) and `AuthorizedPlan`. `APPROVED`, `REJECTED`, `DEFERRED` |
| Manifest validation | **TBD** (proposed: Yuanke; [open issue 3](design/open-issues.md#3-who-validates-and-authorizes-manifests)) | `ProvisioningResult` + `ProvisioningContext` → `DeploymentValidationResult` | Required before deployment: checks the manifests against the approved image, configuration and policy; reserves the service's resources; authorizes the exact bundle |
| Provisioning Worker | Akul | `AuthorizedProvisioning` → `ProvisioningWorkerResult` | Applies the approved YAML to Kubernetes, waits for readiness, returns READY + endpoint; cleans up when the Coordinator asks (after each experiment or failure) |
| Experiment Executor | Lareina (Jiayu) | `AuthorizedPlan` + endpoint → `ExecutionRecord` | Runs the authorized k6 workload against the ready service as an idempotent Kubernetes Job; status, cancel, results. GKE (kind locally), k6 |
| Result Processor | Yuanke | `ResultProcessingInput` → `ExperimentEvidence` | Metrics, quality (`VALID`, `PARTIAL`, `INVALID`), SLO results; persists evidence. k6 output, PostgreSQL, GCS, optional Prometheus |

### Containers

The components above run in **four application containers** ([design/decisions.md D1](design/decisions.md#d1-four-application-containers), [design/code-structure.md](design/code-structure.md)):

| Container | Components | Credentials |
|---|---|---|
| `frontend` | React + TypeScript dashboard (nginx) | none |
| `coordinator-service` | Public API, Coordinator workflow (state machine, parallel join, stop and report) | PostgreSQL |
| `agents-service` | Request Understanding, Experiment Planning, Provisioning and Result Analysis agents; read-only tools; optional RAG | Vertex AI; read-only PostgreSQL role |
| `harness-service` | Request Validator, Policy Validator, Provisioning Worker, Experiment Executor, Result Processor | PostgreSQL, Kubernetes, GCS |

The coordinator calls the agents and the harness over internal HTTP, with the shared contracts as request and response bodies. Supporting infrastructure (PostgreSQL, optional Prometheus and ChromaDB) and the short-lived target deployments and k6 Jobs are not application containers. Where the Supervisor runs is still open.

## 3. Campaign workflow

The team's diagram, with branches and stop rules in [design/workflow.md](design/workflow.md):

![ATLAS end-to-end campaign workflow](reference/ATLAS_Workflow_Parallel.webp)

```mermaid
flowchart LR
    U["Request<br/>intent + Docker image + constraints"] --> RU["Request Understanding"]
    RU --> RV["Request Validator"]
    RV -- "ACCEPTED, user approves" --> S["Coordinator:<br/>start parallel work"]
    S --> PL["Planning Agent"] --> PV["Policy Validator"] -- "authorized experiment" --> J["Coordinator:<br/>wait for both"]
    S --> PA["Provisioning Agent"] --> MV["Manifest validation"] --> PW["Provisioning Worker"] -- "READY + endpoint" --> J
    J --> EX["Executor"] --> CL["Cleanup"] --> RP["Result Processor"] --> AN["Result Analysis"] --> SE{"Coordinator:<br/>stop or continue"}
    SE -- "CONTINUE" --> S
    SE -- "STOP" --> R["Final Report"]
```

The kill switch and runtime limits apply at every step. Changes beyond the approved limits require a new campaign with renewed approval.

## 4. Human-defined rules (enforced outside the agents)

| Rule category | Deterministic behavior |
|---|---|
| Authorization and approval | Allow reviewed images, methods and settings. Check the owner and the approved spec version at launch. Verify the target again at manifest validation and at job submission. Documents cannot grant permissions; users may tighten, not bypass, administrator limits |
| User settings | Keep user-specified settings as given; reject them if they exceed the platform limits rather than changing them; reject proposals that override them |
| Workload feasibility | Distinguish total requests, rate and concurrency. Reject incompatible rates and deadlines and oversized experiment matrices. Ask for revision rather than silently increasing limits |
| Shared budgets | Atomically reserve run slots, CPU, memory and runtime: the Policy Validator for the experiment and the load generator, manifest validation for the service. Apply per-user and platform ceilings; defer work that fits later and reject infeasible requests. Reservations expire if unused |
| Tokens and retries | Reserve input tokens and capped output before every model call; reconcile usage. Bound understanding rounds (3), planning revisions (2), replans (3) and run attempts (2). Missing budget state blocks new calls and runs |
| Runtime and cleanup | Enforce request, rate and time caps. An independent Supervisor handles user stop, health aborts and cleanup, including after failures. Stable run IDs and bounded retries prevent duplicate or unbounded deployments and runs |
| Measurement validity | Require readiness and warm-up; record achieved load; distinguish emergency stops from SLO failures. Execution status, measurement quality and SLO results are reported separately |

Example: one million requests at 500 requests per second cannot fit in ten minutes (at most 300,000 before overhead). ATLAS asks for revision instead of silently raising limits.

## 5. Technology stack

| Layer | Technology |
|---|---|
| Language | Python |
| Model | Gemini ($300 GCP credits per member; no OpenAI or other model provider): `google-genai` with `GEMINI_API_KEY` in development, Vertex AI later |
| Agents | Google ADK, Pydantic (MCP optional) |
| Retrieval (RAG, optional for now) | ChromaDB with Vertex AI embeddings |
| Interface and API | React + TypeScript (Vite), FastAPI |
| Execution | Local milestone: Docker Compose for the service under test (shared `atlas-local` network, CPU and memory limits); GKE later; k6 |
| Data | PostgreSQL (state, records, decisions, evidence); GCS (manifests, raw measurements, logs, reports); Prometheus (optional resource metrics) |
| Delivery | Four application containers (one Dockerfile and `uv` project each), Docker Compose, pre-commit (black, flake8), pytest, GitHub Actions, Pulumi |

## 6. Milestone 2 plan

**Agenda:** finalize the architecture; GCP setup and initial git setup; sample service identification; load generator module; API skeleton with a frontend skeleton based on the Figma designs.

**MS2 scope:** a basic end-to-end skeleton for Docker-image targets (QuickPizza), provisioned each round in parallel with planning on a local kind cluster. `REPOSITORY` targets come later. The Harness covers the current scope, with RAG optional; a trained model (for example for recommendations) may be added later.

**Job split** (team document; every member also builds the API endpoints and UI panels for their components):

| Member | Responsibilities |
|---|---|
| Saumya Saket | Initial git, data flow and database, Coordinator (incl. Supervisor), shared contracts and API setup |
| Jiaqing Dai (Remi) | Request Understanding Agent, Request Validator |
| Akul Mangal | Provisioning Agent, Provisioning Worker, RAG (optional) |
| Jiayu Liu (Lareina) | Experiment Planning Agent, Experiment Executor |
| Yuanke Li (Ada) | Result Analysis Agent, Result Processor, Policy Validator (proposed: manifest validation) |
| Everyone | Frontend, sample service, shared tools |

**Goals:** job split; branches; a low-level design for each part (responsibility, data schema, workflow, technology stack with justification); initial implementation and pull request.
