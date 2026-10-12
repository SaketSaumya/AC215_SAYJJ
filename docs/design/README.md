# ATLAS Design Documentation

Status: **draft for team review** (2026-10-11). These documents turn the agreed architecture ([../architecture.md](../architecture.md)) into the decisions, contracts and conventions every developer needs before building a component. Each component owner adds a low-level design ([lld/TEMPLATE.md](lld/TEMPLATE.md)) on top of them.

## How ATLAS works in one page

A user describes **what** to investigate about an HTTP service (natural language plus an optional JSON spec) and the limits. ATLAS decides **how**.

The decided flow is in [workflow.md](workflow.md) (from the team's [workflow PDF](../reference/ATLAS_Complete_Workflow.pdf)).

1. The **API** stores the request. The **Coordinator**, which owns every transition, asks the **Request Understanding Agent** to turn it into a `CampaignSpec`, asking the user for clarification if needed.
2. The **Request Validator** returns `ACCEPTED`, `BLOCKED` (clarify) or `REJECTED` (terminate). The user reviews and **approves** an accepted spec and its limits.
3. The **Provisioning Worker** deploys the service under test (a Docker image) into an isolated sandbox and waits until it is ready.
4. The Coordinator then loops. The **Planning Agent** updates the campaign plan and proposes one experiment. The **Policy Validator** approves it and reserves budget atomically. The **Experiment Executor** runs it as a k6 job. The **Result Processor** produces `ExperimentEvidence` (execution status, measurement validity, SLO result). The **Result Analysis Agent** reports findings and hypotheses and critiques the plan.
5. The deterministic **Stop Evaluator** decides `CONTINUE` or `STOP` (budget, precision, cancellation, failure). On stop, the service is torn down and a **final report** gives evidence, estimate, uncertainty and limits.

A separate **Supervisor** process enforces the kill switch, deadlines and cleanup, independently of the Coordinator.

The backend is a **modular monolith**: one Python codebase and one container image, run as three processes (`api`, `coordinator`, `supervisor`). The frontend runs in its own container. The only containers created dynamically are the service under test and the k6 load generator for each campaign.

## Documents

| Document | Read it if you… |
|---|---|
| [workflow.md](workflow.md) | want the decided end-to-end flow, its branches, failure paths and stop rules (start here) |
| [decisions.md](decisions.md) | want to know what was chosen, what was rejected, and why (also our justification for TFs) |
| [code-structure.md](code-structure.md) | are about to write code: repository layout, processes, import rules, stubs, configuration |
| [contracts.md](contracts.md) | build or call any component: every typed contract and component interface |
| [database.md](database.md) | read or write data: ER diagram, tables, who writes what |
| [api.md](api.md) | build the frontend or the API: REST endpoints and payloads |
| [coordinator.md](coordinator.md) | need the campaign lifecycle: state machine, step loop, locking, supervisor, kill switch |
| [execution.md](execution.md) | work on provisioning, the executor or the result processor: containers, k6, metrics |
| [agents.md](agents.md) | build an agent or tool: Google ADK conventions, token budgets, RAG |
| [dataflow.md](dataflow.md) | want to see how data moves and where it is stored |
| [user-interaction.md](user-interaction.md) | work on the UI or user-facing behavior: screens, flows, sequences |
| [development.md](development.md) | set up your machine, run tests, open a PR |
| [lld/TEMPLATE.md](lld/TEMPLATE.md) | write your component's low-level design (MS2 deliverable) |

## Ownership

**Every member owns the full slice of their components:** the backend code, the REST endpoints ([api.md](api.md#ownership)) and the frontend screens or panels that show them ([user-interaction.md](user-interaction.md#1-screens)), plus their tests and LLD.

| Member | Components | Backend code (under `src/api-service/atlas/`) | API routers |
|---|---|---|---|
| Jiayu Liu (Lareina) | Experiment Planning Agent, Experiment Executor | `agents/planning/`, `harness/executor/` | `experiments.py` |
| Yuanke Li (Ada) | Result Analysis Agent, Result Processor, Policy Validator | `agents/analysis/`, `harness/result_processor/`, `harness/policy_validator/` | `analysis.py`, `policy.py` |
| Akul Mangal | Provisioning Worker (MS2, images), Provisioning Agent (after MS2, git), RAG | `harness/provisioning_worker/`, `agents/provisioning/`, `rag/` | `targets.py`, `deployments.py`, `documents.py` |
| Jiaqing Dai | Request Understanding Agent, Request Validator | `agents/request_understanding/`, `harness/request_validator/` | `clarification.py` |
| Saumya Saket | Repository and CI, contracts, database, Coordinator, Supervisor | `contracts/`, `db/`, `coordinator/`, shared `api/` (app, auth, errors) | `health.py`, `auth.py`, `campaigns.py`, `admin.py` |
| Everyone | Frontend (Reflex), sample service, RAG corpus, shared tools | `src/frontend/`, `corpus/`, `tools/` | |

## Glossary

| Term | Meaning |
|---|---|
| Campaign | One user investigation: a request, an approved spec, a deployed target and a series of experiments |
| Spec version | Each resolved `CampaignSpec` is stored as a new version; the user approves one specific version |
| Target | A service that may be tested: an approved container image plus port and health path |
| Deployment | One running copy of a target inside a campaign's sandbox |
| Campaign plan | The planner's strategy, updated every round |
| Experiment | One approved load configuration proposed by the planner. Findings cite experiment IDs |
| Execution | One attempt to run an experiment as a k6 job; retries create a new execution. `execution_id` is unique and makes submission idempotent |
| Evidence | The processed measurements of one execution: execution status, measurement validity and SLO result, kept separate |
| Stop Evaluator | The Coordinator's deterministic `CONTINUE`/`STOP` decision after each round |
| Step | One unit of Coordinator work: advance one campaign by one state transition |
| Lease | A time-limited lock a Coordinator holds on a campaign while it runs a step |
| Kill switch | User stop (one campaign) or the admin switch (all launches); enforced by the Supervisor |
