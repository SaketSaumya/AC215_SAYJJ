# ATLAS Design Documentation

For the MS4 application architecture, implemented screen flow and API summary, start with the [MS4 application design](../ms4/application-design.md). The documents below preserve the original design and detailed component decisions.

These documents record the architecture and design decisions. Some detailed sections describe future cloud deployment; for the current local implementation, use the service and component README guides linked below. The design follows:

- the team's design document (agents, harness and data schema, 2026-10-12);
- the team's workflow diagram ([ATLAS_Workflow_Parallel.webp](../reference/ATLAS_Workflow_Parallel.webp)), which supersedes the earlier [workflow PDF](../reference/ATLAS_Complete_Workflow.pdf).

**Current local workflow:** the Coordinator integrates request understanding/validation, planning, policy decisions, Compose provisioning, real k6 execution, evidence processing, analysis, and reporting. Agent modes can be selected independently for offline or Gemini runs.

Component guides: [Policy Validator](../../src/harness-service/atlas_harness/policy_validator/README.md), [Result Processor](../../src/harness-service/atlas_harness/result_processor/README.md), and [Result Analysis Agent](../../src/agents-service/atlas_agents/analysis/README.md). Active shared models live in `shared/contracts/atlas_contracts`; policy/evidence HTTP messages currently live in `atlas_coordinator.messages`. These implementations take precedence over draft schemas in [contracts.md](contracts.md).

Conflicts and gaps are collected in [open-issues.md](open-issues.md). Each owner adds a low-level design ([lld/TEMPLATE.md](lld/TEMPLATE.md)).

## How ATLAS works in one page

The user specifies **what** to investigate about an HTTP service, and the constraints, through natural language plus an optional JSON spec. ATLAS decides **how**. Settings the user does specify, including the service's CPU and memory, take precedence over agent choices within the platform limits. The full flow is in [workflow.md](workflow.md). Checking a multi-step user journey instead of one request's capacity is described in [user-flows.md](user-flows.md).

1. The **API** stores the request. The **Coordinator** (deterministic, stateful) owns every transition.
2. The **Request Understanding Agent** turns the request into a `CampaignSpec`, asking the user for missing information for up to 3 rounds.
3. The **Request Validator** returns `ACCEPTED`, `BLOCKED` (ask the user) or `REJECTED`. The user approves an accepted spec.
4. Each round, the Coordinator starts **two branches in parallel** and waits for both:
   - **Branch A, experiment:** the **Experiment Planning Agent** (planner → critic → reviser) designs the workload and experiment, and the **Policy Validator** authorizes it.
   - **Branch B, service under test:** the **Provisioning Agent** proposes a Compose configuration for the campaign's current service settings. The **Provisioning Worker** validates it through `authorize()`, deploys it, and waits for readiness.

   Then the **Experiment Executor** runs the k6 workload against the ready service, and the deployment is cleaned up. The **Result Processor** produces `ExperimentEvidence`, with execution status, quality and SLO results kept separate. The **Result Analysis Agent** returns findings, hypotheses and recommendations.
5. The deterministic **Stop Evaluator** decides to continue or stop (budget, precision, cancellation, failure). A **final report** gives evidence, estimate, uncertainty and limits.

The Coordinator workflow runner handles campaign work and maintenance; execution and deployment operations also enforce their own checks and timeouts.

ATLAS runs as **four application containers** ([D1](decisions.md#d1-four-application-containers), [code-structure.md](code-structure.md)): `frontend` (React/Vite), `coordinator-service` (public API and campaign workflow), `agents-service` (all four agents, Gemini) and `harness-service` (validators, Compose worker, k6 executor and evidence processing). The coordinator calls agents and harness over internal HTTP, with the shared contracts as request bodies. Shared libraries (`shared/contracts`, `shared/persistence`, `shared/storage`) are not containers. The current local workflow deploys the service under test using Docker Compose and runs k6 in temporary containers on `atlas-local`. Kubernetes/GKE describes a future deployment target.

## Documents

| Document | Read it if you… |
|---|---|
| [workflow.md](workflow.md) | want the end-to-end flow, branches, failure paths and stop rules (start here) |
| [open-issues.md](open-issues.md) | want the conflicts and gaps that need a team decision |
| [contracts.md](contracts.md) | build or call any component: every typed contract and interface |
| [coordinator.md](coordinator.md) | need the campaign lifecycle: phases, step loop, locking, Supervisor, kill switch |
| [agents.md](agents.md) | build an agent or tool: the four agents, ADK and Gemini, token budgets, tools, optional RAG |
| [execution.md](execution.md) | work on provisioning, execution or result processing on Kubernetes |
| [database.md](database.md) | read or write data: ER diagram, tables, who writes what |
| [api.md](api.md) | build endpoints or UI: REST endpoints by owner, payloads |
| [dataflow.md](dataflow.md) | want to see how data moves and where it is stored |
| [user-interaction.md](user-interaction.md) | work on the UI: screens, flows, sequences |
| [decisions.md](decisions.md) | want what was chosen, what was rejected, and why (also our justification for TFs) |
| [code-structure.md](code-structure.md) | are about to write code: layout, processes, import rules, stubs, configuration |
| [development.md](development.md) | set up your machine, run tests, open a PR |
| [lld/TEMPLATE.md](lld/TEMPLATE.md) | write your component's low-level design (MS2 deliverable) |

## Ownership

From the team's job split. **Every member also builds the API endpoints ([api.md](api.md#ownership)) and frontend panels ([user-interaction.md](user-interaction.md#1-screens)) for their own components**, plus tests and an LLD.

| Member | Components | Code locations (see four-container layout) | API routers |
|---|---|---|---|
| Saumya Saket | Initial git, data flow and database, Coordinator (with Stop Evaluator and final report), Supervisor, contracts, shared API setup | `src/coordinator-service/`, `shared/contracts/`, `shared/persistence/` | `health.py`, `auth.py`, `campaigns.py`, `admin.py` |
| Jiaqing Dai (Remi) | Request Understanding Agent, Request Validator | `src/agents-service/atlas_agents/request_understanding/`, `src/harness-service/atlas_harness/request_validator/` | `clarification.py` |
| Akul Mangal | Provisioning Agent, Provisioning Worker, RAG (optional for now) | `src/agents-service/atlas_agents/provisioning/`, `src/harness-service/atlas_harness/provisioning_worker/`, agents `rag/` | `targets.py`, `deployments.py`, `documents.py` |
| Jiayu Liu (Lareina) | Experiment Planning Agent, Experiment Executor | `src/agents-service/atlas_agents/planning/`, `src/harness-service/atlas_harness/executor/` | `experiments.py` |
| Yuanke Li (Ada) | Result Analysis Agent, Result Processor, Policy Validator; proposed: manifest validation (owner TBD, [open issue 3](open-issues.md#3-who-validates-and-authorizes-manifests)) | `src/agents-service/atlas_agents/analysis/`, `src/harness-service/atlas_harness/result_processor/`, harness `policy_validator/`; manifest-validation placement TBD, no separate component scaffolded | `analysis.py`, `policy.py` |
| Everyone | Frontend (React), sample service, shared tools, RAG corpus (if RAG is enabled) | `src/frontend/`, `corpus/`, agents `tools/` | |

## Glossary

| Term | Meaning |
|---|---|
| Campaign | One user investigation: request, approved spec, experiments, final report. `status` is `ACTIVE`, `FINISHED`, `FAILED` or `CANCELLED`; `phase` is the Coordinator's detailed state |
| Request draft | The values gathered so far across understanding rounds, saved by the Coordinator |
| Spec version | Each resolved `CampaignSpec` is a new version; the user approves one version |
| Target | What is tested: an `IMAGE` (deployed by ATLAS), an allow-listed `ENDPOINT`, or later a `REPOSITORY` |
| Service configuration | CPU, memory, replicas and port of the service under test. User values win; defaults fill the rest; the planner may change unset fields from the next round on |
| Round | One iteration: branch A (plan + policy) and branch B (provision) in parallel, then run, process, analyze, evaluate |
| Experiment | One proposed and approved `ExperimentSpec` (workload and experiment design). Findings cite experiment IDs |
| Run | One attempt to execute an experiment as a k6 Job against the round's deployment. `run_id` names the Job and makes retries idempotent |
| Authorized plan | The Policy Validator's approval of a run, with the exact resources, a reservation and an expiry |
| Evidence | The processed result of a run: execution status, quality (`VALID`, `PARTIAL`, `INVALID`) and SLO results, kept separate |
| Feedback | The Analysis Agent's findings, hypotheses (never confirmed) and recommendations for the next round |
| Stop Evaluator | The Coordinator's deterministic `CONTINUE`/`STOP` decision |
| Lease | A time-limited lock a Coordinator holds on a campaign while it runs a step |
| Kill switch | User stop (one campaign) or the admin switch (everything), enforced by the Supervisor |
