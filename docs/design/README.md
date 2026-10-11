# ATLAS Design Documentation

Status: **draft for team review** (2026-10-11). These documents turn the agreed architecture ([../architecture.md](../architecture.md)) into the decisions, contracts and conventions every developer needs before building a component. Each component owner adds a low-level design ([lld/TEMPLATE.md](lld/TEMPLATE.md)) on top of them.

## How ATLAS works in one page

A user describes **what** to investigate about an HTTP service (natural language plus an optional JSON spec) and the limits. ATLAS decides **how**.

1. The **API** stores the request. A **Coordinator** process picks it up and asks the **Request Understanding Agent** to turn it into a `CampaignSpec`, asking the user for clarification if needed.
2. The **Request Validator** checks the spec against the platform policy. The user reviews and **approves** the spec and its limits.
3. The **Provisioning Worker** deploys the service under test (a Docker image) into an isolated sandbox and waits until it is ready.
4. The Coordinator then loops. The **Planning Agent** proposes the next load test. The **Policy Validator** authorizes it and reserves budget. The **Experiment Executor** runs k6 against the service. The **Result Processor** turns raw output and Prometheus metrics into `ExperimentEvidence`. The **Analysis Agent** decides whether the objective is met.
5. The loop ends when the objective is met, the budget is spent or the user stops it. The service is torn down and a report is shown.

A separate **Supervisor** process enforces the kill switch, deadlines and cleanup, independently of the Coordinator.

The backend is a **modular monolith**: one Python codebase and one container image, run as three processes (`api`, `coordinator`, `supervisor`). The frontend runs in its own container. The only containers created dynamically are the service under test and the k6 load generator for each campaign.

## Documents

| Document | Read it if you… |
|---|---|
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

| Member | Components | Code (under `src/api-service/atlas/`) |
|---|---|---|
| Jiayu Liu (Lareina) | Experiment Planning Agent, Experiment Executor | `agents/planning/`, `harness/executor/` |
| Yuanke Li (Ada) | Result Analysis Agent, Result Processor, Policy Validator | `agents/analysis/`, `harness/result_processor/`, `harness/policy_validator/` |
| Akul Mangal | Provisioning Worker (MS2, images), Provisioning Agent (after MS2, git), RAG | `harness/provisioning_worker/`, `agents/provisioning/`, `rag/` |
| Jiaqing Dai | Request Understanding Agent, Request Validator | `agents/request_understanding/`, `harness/request_validator/` |
| Saumya Saket | Repository and CI, contracts, database, API, Coordinator, Supervisor, frontend | `contracts/`, `db/`, `api/`, `coordinator/`, `src/frontend/` |
| Everyone | Sample service and RAG corpus, shared tools | `corpus/`, `tools/` |

## Glossary

| Term | Meaning |
|---|---|
| Campaign | One user investigation: a request, an approved spec, a deployed target and a series of experiments |
| Spec version | Each resolved `CampaignSpec` is stored as a new version; the user approves one specific version |
| Target | A service that may be tested: an approved container image plus port and health path |
| Deployment | One running copy of a target inside a campaign's sandbox |
| Experiment | One policy-authorized load configuration proposed by the planner |
| Trial | One execution of an experiment (a repetition or a retry); the unit the executor runs. `trial_id` is unique |
| Evidence | The processed, validated measurements of one trial |
| Step | One unit of Coordinator work: advance one campaign by one state transition |
| Lease | A time-limited lock a Coordinator holds on a campaign while it runs a step |
| Kill switch | User stop (one campaign) or the admin switch (all launches); enforced by the Supervisor |
