# ATLAS System Architecture

This is the team's agreed architecture (2026-10-10, updated 2026-10-11). The detailed design (contracts, database, API, Coordinator, execution, agents, data flow, user flows and conventions) is in [design/](design/README.md); the reasons for each choice are in [design/decisions.md](design/decisions.md). Each owner adds a low-level design for their component (responsibility, data schema, workflow, technology stack with justification) during Milestone 2, using [design/lld/TEMPLATE.md](design/lld/TEMPLATE.md).

## 1. Request contract

The user specifies **what** to investigate and the constraints. ATLAS determines **how** to conduct the investigation.

### Hybrid input model

ATLAS accepts two complementary forms of input:

- **Natural-language intent:** high-level investigation goals, hypotheses of interest, and preferences.
- **Structured campaign specification (JSON):** machine-verifiable objectives, targets, and constraints.

Structured constraints take precedence over natural-language guidance.

### Structured campaign specification

| Section | Contents |
|---|---|
| Target | The system under test: a container image (or image archive), or source code with a provisioning specification (git repository with a Dockerfile). The Milestone 2 skeleton works with Docker images |
| Objective | Performance characterization (measure performance under a specified workload); capacity estimation (maximum sustainable workload subject to SLO constraints); bottleneck diagnosis (investigate potential performance bottlenecks) |
| Constraints | **Budget:** max experiments, max total runtime, max cost. **Execution:** max requests per second, max concurrency, max experiment duration. **Environment:** resource limits, allowed targets |

## 2. Components

```mermaid
flowchart TB
    C["ATLAS Coordinator<br/>deterministic, stateful"]
    subgraph Agents["Reasoning agents"]
        RU["Request Understanding"]
        PL["Experiment Planning<br/>planner-critic"]
        AN["Result Analysis"]
    end
    subgraph Tools["Shared tool layer (restricted)"]
        KR["Knowledge retrieval<br/>docs, API specs, runbooks"]
        EV["Experiment evidence<br/>PostgreSQL: metrics, history"]
        CT["Computation tools<br/>optimization, statistics, comparisons"]
    end
    VS["RAG vector store<br/>ChromaDB"]
    subgraph Harness["ATLAS Harness (deterministic)"]
        RV["Request Validator"]
        PV["Policy Validator"]
        EX["Experiment Executor<br/>GKE + k6"]
        RP["Result Processor<br/>Prometheus, Postgres, GCS"]
    end
    SUT["Service under test<br/>isolated sandbox"]
    C <--> RU
    C <--> PL
    C <--> AN
    RU --> Tools
    PL --> Tools
    AN --> Tools
    KR -.-> VS
    C -- "privileged operations" --> RV
    RV --> PV --> EX --> RP
    EX -- "load" --> SUT
    SUT -- "metrics, logs" --> RP
    RP -- "ExperimentEvidence" --> EV
```

Design rules:

- Agents handle semantic understanding, reasoning and planning. The harness handles deterministic validation and execution.
- Agents do not communicate directly. The Coordinator orchestrates every agent invocation and information exchange.
- Agents may invoke read-only, side-effect-free tools (SQL, metrics, optimization, RAG, MCP). Agents never call each other or submit experiments. Privileged or state-changing operations go only from the Coordinator to the harness.
- The Coordinator owns campaign state; the harness owns experiment execution state. Both persist their transitions.

### ATLAS Coordinator

A deterministic, stateful workflow orchestrator that owns every transition of each experimentation campaign, including deploying and tearing down the service under test. It invokes the reasoning agents and the harness, runs the deterministic Stop Evaluator after every round (budget, precision, cancellation, failure), and produces the final report. It keeps all campaign state in PostgreSQL and advances one campaign by one step at a time, so it survives restarts and scales to several replicas; a separate Supervisor process enforces stop requests, the kill switch, deadlines and cleanup ([design/coordinator.md](design/coordinator.md)). Language: Python.

### Reasoning agents

Stack: Python, Gemini on Vertex AI as the model, Google's Agent Development Kit (ADK, taught in the course) as the agent framework, Pydantic for structured I/O, native Python tools (MCP optional). Agents ground their reasoning through RAG over ChromaDB ([design/agents.md](design/agents.md)).

| Agent | Input → output | Capabilities |
|---|---|---|
| Request Understanding | `CampaignRequest` → `RequestUnderstandingResult` | Turns a possibly incomplete hybrid request into a validated, executable campaign specification: natural-language intent interpretation, structured specification generation, tool-assisted specification resolution. Outcome is `RESOLVED`, `INCOMPLETE` (clarification requested) or `UNSUPPORTED` |
| Experiment Planning | `PlanningContext` → `PlanningResult` | Designs and adaptively refines experiments from campaign objectives, historical evidence and resource constraints: campaign-level strategy, adaptive experiment selection, each round returns an updated campaign plan and one typed `ExperimentProposal` or `NO_PROPOSAL`; uses the Result Analysis Agent's critic feedback. Tools: evidence queries, optimization, retrieval |
| Result Analysis | `AnalysisContext` → `AnalysisResult` | Interprets validated evidence and identifies trends, anomalies and potential bottlenecks. Findings cite experiment IDs; hypotheses remain unverified; uncertainties and next-step advice are explicit. Acts as the critic of the planner's strategy (critic feedback) |
| Provisioning | Source reference → provisioning specification | Derives how to build and run a service from its git repository for the Provisioning Worker. Needed only for git targets (after Milestone 2); for Docker images the Coordinator builds the provisioning specification directly |

### ATLAS Harness

A deterministic subsystem that validates, executes, monitors and processes experiments under explicit safety and resource constraints. Language: Python or Go.

| Component | Input → output | Responsibilities | Technology |
|---|---|---|---|
| Request Validator | `CampaignSpec` → `CampaignValidationResult` | Schema, scope, authorization and readiness checks: required fields, supported objectives, allowed targets and limits, consistent and feasible constraints. Outcome is `ACCEPTED`, `BLOCKED` (clarify with the user) or `REJECTED` (terminate); only accepted specs enter planning | Python, Pydantic |
| Policy Validator | `ExperimentProposal` + `CampaignState` + `PlatformPolicy` → `PolicyDecision` | Enforces RPS, concurrency and duration limits; checks and reserves remaining campaign budget; enforces execution quotas and prevents conflicting experiments; issues execution authorization. Outcome is `APPROVED`, `REJECTED` (replan) or `DEFERRED` (wait) | Python, PostgreSQL |
| Experiment Executor | `AuthorizedExperiment` → `ExecutionResult` | Independently re-verifies target authorization; creates and monitors an idempotently identified k6 job in an isolated sandbox; tracks status, timeouts and cancellations; collects logs and raw measurement artifacts | Docker (MS2), GKE, k6 |
| Result Processor | `ExecutionResult` + raw metrics → `ExperimentEvidence` | Metrics aggregation, SLO evaluation, measurement validity, persistence. Keeps execution status, measurement validity and SLO result separate | k6 output, PostgreSQL, GCS (Prometheus optional) |
| Provisioning Worker | Provisioning specification → deployed service | Deploys the service under test into an isolated, resource-limited sandbox, confirms readiness, resets it when needed and tears it down. Needed from Milestone 2 for Docker images; builds images from git repositories later | Docker (MS2), GKE |

## 3. Campaign workflow

The team's decided end-to-end flow ([design/workflow.md](design/workflow.md); original: [reference/ATLAS_Complete_Workflow.pdf](reference/ATLAS_Complete_Workflow.pdf)), with the user approval gate and provisioning that the team lead confirmed:

```mermaid
flowchart LR
    U["1 Campaign Request<br/>NL + JSON"] --> RU["2 Request Understanding"]
    RU -- "INCOMPLETE" --> U
    RU -- "RESOLVED" --> RV["3 Request Validator"]
    RV -- "BLOCKED" --> U
    RV -- "ACCEPTED" --> AP["User approves<br/>spec and limits"]
    AP --> PW["Provisioning<br/>deploy service under test"]
    PW --> PL["4 Experiment Planning"]
    PL -- "proposal" --> PV["5 Policy Validator"]
    PV -- "REJECTED: replan" --> PL
    PV -- "APPROVED" --> EX["6 Experiment Executor"]
    EX --> RP["7 Result Processor"]
    RP -- "INVALID: retry / replan" --> PV
    RP -- "evidence" --> AN["8 Result Analysis"]
    AN --> SE{"9 Stop Evaluator"}
    PL -- "NO_PROPOSAL" --> SE
    SE -- "CONTINUE" --> PL
    SE -- "STOP" --> R["10 Final Report"]
```

The kill switch and runtime limits apply at every step. Changes beyond the approved limits require a new campaign with renewed approval.

## 4. Human-defined rules (enforced outside the agents)

| Rule category | Deterministic behavior |
|---|---|
| Authorization and approval | Allow reviewed images, networks, methods and settings. Check owner and approved plan version at launch. Documents cannot grant permissions; users may tighten, not bypass, administrator limits |
| Workload feasibility | Distinguish total requests, rate and concurrency. Reject incompatible rates and deadlines and oversized experiment matrices. Ask for revision rather than silently increasing limits |
| Shared budgets | Atomically reserve slots, CPU, memory and runtime for targets, generators and dependencies. Apply batch and project ceilings across users; queue work that fits later and reject infeasible requests |
| Tokens and retries | Check step and call limits; reserve input tokens and capped output before every model call. Count retries and retrieval or summary calls; reconcile usage. Missing budget state blocks new calls and launches. The agent cannot refill allowances |
| Runtime and cleanup | Enforce request, rate and time caps. An independent controller handles user stop, health aborts and cleanup. Unique execution IDs and bounded retries prevent duplicate or unbounded launches |
| Measurement validity | Require readiness, warm-up and reset state. Record achieved load and distinguish pass/fail thresholds from emergency stops. Mark incomplete or generator-limited runs as invalid measurements; execution success, measurement validity and SLO result are reported separately |

Example: one million requests at 500 requests per second cannot fit in ten minutes (at most 300,000 before overhead). ATLAS asks for revision instead of silently raising limits.

## 5. Technology stack

| Layer | Technology |
|---|---|
| Language | Python (Go optional in the harness) |
| Model | Gemini on Vertex AI (GCP credits; no other model provider) |
| Agents | Google ADK, Pydantic (MCP optional) |
| Retrieval (RAG) | ChromaDB with Vertex AI embeddings |
| Interface and API | Reflex (Python, compiles to React), FastAPI |
| Execution | Docker (Milestone 2), GKE (Jobs, Resource Quotas), k6 |
| Data | PostgreSQL (campaign state, configurations, aggregated results), Prometheus with cAdvisor (time-series metrics), GCS (raw measurements, logs, artifacts) |
| Delivery | uv, Docker, Docker Compose, pre-commit (black, flake8), pytest, GitHub Actions, Pulumi |

## 6. Milestone 2 plan

**Agenda:** finalize architecture; GCP setup and initial git setup; sample service identification; load generator module; API skeleton with frontend skeleton (imported from Figma).

**Scope for MS2:** a basic end-to-end skeleton that works with Docker images, which ATLAS deploys itself through the Provisioning Worker. Later work follows the milestone plan; building from git repositories (Provisioning Agent, and the build path of the Worker) comes after the Docker-image skeleton. The harness and RAG cover the current scope; a trained model (for example for recommendations) may be added later.

**Job split:**

| Member | Responsibilities |
|---|---|
| Lareina (Jiayu Liu) | Experiment Planning Agent, Experiment Executor |
| Ada (Yuanke Li) | Result Analysis Agent, Result Processor, Policy Validator |
| Akul Mangal | Provisioning Worker (MS2, Docker images), RAG (ingestion, vector store, knowledge-retrieval tool), Provisioning Agent (after MS2, git repositories) |
| Jiaqing Dai | Request Understanding Agent, Request Validator |
| Saumya Saket | Initial git setup and CI, shared contracts, data flow and database, Coordinator and Supervisor, shared API setup (app, authentication, conventions) |
| Everyone | API endpoints and frontend screens for their own components; sample service, RAG corpus, shared tools |

**Goals:** job split; create branches; low-level design of each part (responsibility, data schema, workflow, technology stack with justification); initial implementation and pull request.
