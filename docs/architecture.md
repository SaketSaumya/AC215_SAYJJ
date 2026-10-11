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
- Agents may invoke authorized, restricted tools for retrieval and computation. Privileged or state-changing operations must go through the Coordinator and the harness.

### ATLAS Coordinator

A deterministic, stateful workflow orchestrator that manages the lifecycle of each experimentation campaign, including deploying and tearing down the service under test. It interacts with the reasoning agents and the harness. It keeps all campaign state in PostgreSQL and advances one campaign by one step at a time, so it survives restarts and scales to several replicas; a separate Supervisor process enforces stop requests, the kill switch, deadlines and cleanup ([design/coordinator.md](design/coordinator.md)). Language: Python.

### Reasoning agents

Stack: Python, Gemini on Vertex AI as the model, Google's Agent Development Kit (ADK, taught in the course) as the agent framework, Pydantic for structured I/O, native Python tools (MCP optional). Agents ground their reasoning through RAG over ChromaDB ([design/agents.md](design/agents.md)).

| Agent | Input → output | Capabilities |
|---|---|---|
| Request Understanding | `CampaignRequest` → `RequestUnderstandingResult` | Turns a possibly incomplete hybrid request into a validated, executable campaign specification: natural-language intent interpretation, structured specification generation, tool-assisted specification resolution. Outcome is `RESOLVED`, `INCOMPLETE` (clarification requested) or `UNSUPPORTED` |
| Experiment Planning | `PlanningContext` → `PlanningResult` | Designs and adaptively refines experiments from campaign objectives, historical evidence and resource constraints: campaign-level strategy, adaptive experiment selection, proposals refined through planner–critic feedback. Tools: historical retrieval, optimization engine |
| Result Analysis | `AnalysisContext` → `AnalysisResult` | Interprets measurements and identifies trends, anomalies and potential bottlenecks; evaluates progress toward objectives and flags insufficient evidence; generates evidence-grounded hypotheses and recommendations for subsequent experiments |
| Provisioning | Source reference → provisioning specification | Derives how to build and run a service from its git repository for the Provisioning Worker. Needed only for git targets (after Milestone 2); for Docker images the Coordinator builds the provisioning specification directly |

### ATLAS Harness

A deterministic subsystem that validates, executes, monitors and processes experiments under explicit safety and resource constraints. Language: Python or Go.

| Component | Input → output | Responsibilities | Technology |
|---|---|---|---|
| Request Validator | `CampaignSpec` → `CampaignValidationResult` | Schema validation (required fields, supported objectives, valid configurations); authorization (testing permissions, target accessibility, workload readiness); constraint consistency (conflicting or infeasible constraints) | Python, Pydantic |
| Policy Validator | `ExperimentProposal` + `CampaignState` + `PlatformPolicy` → `PolicyDecision` | Enforces RPS, concurrency and duration limits; checks and reserves remaining campaign budget; enforces execution quotas and prevents conflicting experiments; issues execution authorization | Python, PostgreSQL |
| Experiment Executor | `AuthorizedExperiment` → `ExecutionResult` | Submits authorized experiments to isolated sandboxes on GCP; tracks status, timeouts, retries and cancellations; collects logs and raw measurement artifacts | GKE, k6 |
| Result Processor | `ExecutionResult` + raw metrics → `ExperimentEvidence` | Metrics aggregation, anomaly detection, result persistence | Prometheus, PostgreSQL, GCS |
| Provisioning Worker | Provisioning specification → deployed service | Deploys the service under test into an isolated, resource-limited sandbox, confirms readiness, resets it when needed and tears it down. Needed from Milestone 2 for Docker images; builds images from git repositories later | Docker (MS2), GKE |

## 3. Campaign workflow

```mermaid
flowchart LR
    U["User request<br/>NL + JSON"] --> RU["Request Understanding"]
    RU -- "INCOMPLETE" --> U
    RU -- "RESOLVED" --> RV["Request Validator"]
    RV -- "valid" --> AP["User approves<br/>plan and limits"]
    AP --> PW["Provisioning Worker<br/>deploy service under test"]
    PW -- "ready" --> PL["Experiment Planning"]
    PL -- "proposal" --> PV["Policy Validator"]
    PV -- "rejected" --> PL
    PV -- "authorized" --> EX["Experiment Executor"]
    EX -- "raw results" --> RP["Result Processor"]
    RP -- "evidence" --> AN["Result Analysis"]
    AN --> D{"Objective met or<br/>budget spent?"}
    D -- "no" --> PL
    D -- "yes" --> T["Teardown"]
    T --> R["Report and dashboard"]
```

The kill switch and runtime limits apply at every step. Any change beyond the approved limits requires renewed user approval.

## 4. Human-defined rules (enforced outside the agents)

| Rule category | Deterministic behavior |
|---|---|
| Authorization and approval | Allow reviewed images, networks, methods and settings. Check owner and approved plan version at launch. Documents cannot grant permissions; users may tighten, not bypass, administrator limits |
| Workload feasibility | Distinguish total requests, rate and concurrency. Reject incompatible rates and deadlines and oversized experiment matrices. Ask for revision rather than silently increasing limits |
| Shared budgets | Atomically reserve slots, CPU, memory and runtime for targets, generators and dependencies. Apply batch and project ceilings across users; queue work that fits later and reject infeasible requests |
| Tokens and retries | Check step and call limits; reserve input tokens and capped output before every model call. Count retries and retrieval or summary calls; reconcile usage. Missing budget state blocks new calls and launches. The agent cannot refill allowances |
| Runtime and cleanup | Enforce request, rate and time caps. An independent controller handles user stop, health aborts and cleanup. Unique trial IDs and bounded retries prevent duplicate or unbounded launches |
| Measurement validity | Require readiness, warm-up and reset state. Record achieved load and distinguish pass/fail thresholds from emergency stops. Flag incomplete or generator-limited runs as inconclusive |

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
| Saumya Saket | Initial git setup and CI, shared contracts, data flow and database, API, Coordinator and Supervisor, frontend |
| Everyone | Sample service, RAG corpus, shared tools |

**Goals:** job split; create branches; low-level design of each part (responsibility, data schema, workflow, technology stack with justification); initial implementation and pull request.
