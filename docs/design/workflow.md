# Campaign Workflow

This is the team's **decided end-to-end flow**. The original is [ATLAS_Complete_Workflow.pdf](../reference/ATLAS_Complete_Workflow.pdf). Every other design document follows it. Two steps that the PDF leaves implicit were confirmed separately (2026-10-11): the **user approval gate** after the Request Validator accepts the spec, and **provisioning** of the service under test before the first planning round.

## 1. The flow

```mermaid
flowchart TB
    S1["1. Campaign Request<br/>natural-language intent + structured spec"]
    S2["2. Request Understanding Agent<br/>interpret, discover, resolve; typed result"]
    S3["3. Request Validator<br/>schema, scope, authorization, readiness"]
    AP["User approval<br/>spec and limits"]
    PW["Provisioning<br/>deploy service under test"]
    S4["4. Experiment Planning Agent<br/>strategy + next typed proposal"]
    S5["5. Policy Validator<br/>limits, atomic budget / resource admission"]
    S6["6. Experiment Executor<br/>authorized k6 job on Docker / GKE"]
    S7["7. Result Processor<br/>metrics, SLO, validity, persistence"]
    S8["8. Result Analysis Agent<br/>findings, hypotheses, critic feedback"]
    S9{"9. Coordinator Stop Evaluator<br/>budget, precision, cancellation, failure"}
    S10["10. Final Report<br/>evidence, estimate, uncertainty, limits"]
    ES[("Evidence Store<br/>PostgreSQL: state, summaries, decisions<br/>GCS: raw metrics, logs, artifacts")]

    S1 --> S2 --> S3
    S3 -- "ACCEPTED" --> AP --> PW --> S4
    S4 --> S5 --> S6 --> S7 --> S8 --> S9
    S9 -- "CONTINUE" --> S4
    S9 -- "STOP" --> S10
    S7 -- "persist evidence" --> ES
    ES -- "retrieve on next round" --> S8

    S2 -. "INCOMPLETE: clarify" .-> S1
    S3 -. "BLOCKED: clarify user" .-> S1
    S3 -. "REJECTED: terminate" .-> X["Terminated"]
    S4 -. "NO_PROPOSAL" .-> S9
    S5 -. "REJECTED: replan" .-> S4
    S5 -. "DEFERRED: wait" .-> S5
    S6 -. "job failure: retry / fail" .-> S5
    S7 -. "INVALID metrics: retry / replan" .-> S5
```

**Control rules (from the PDF).**

1. The Coordinator owns every transition and invokes all agents.
2. Agents never call each other directly and never submit experiments.
3. Agent tools are read-only and side-effect-free: SQL, metrics, optimization, RAG, MCP.
4. Privileged actions go only from the Coordinator to the Harness.
5. The Coordinator owns campaign state; the Harness owns experiment execution state. Both persist their transitions.

## 2. Steps and contracts

| # | Step | Owner | Input → output | Outcomes |
|---|---|---|---|---|
| 1 | Campaign Request | API | user input → `CampaignRequest` (intent + partial spec: target, objective, workload, SLO, budget, limits) | |
| 2 | Request Understanding Agent | Jiaqing | `CampaignRequest` → `RequestUnderstandingResult` | `RESOLVED`, `INCOMPLETE` (clarify), `UNSUPPORTED` (terminate) |
| 3 | Request Validator | Jiaqing | `CampaignSpec` → `CampaignValidationResult` | `ACCEPTED`, `BLOCKED` (clarify user), `REJECTED` (terminate). Only accepted specs go further |
| — | User approval | Saumya (UI, API) | accepted spec → approved spec version | approve, or decline (stop) |
| — | Provisioning | Akul | `ProvisioningSpec` → `Deployment` | ready, or fail |
| 4 | Experiment Planning Agent | Jiayu | `PlanningContext` (spec + campaign plan + validated evidence + critic feedback + remaining budget) → `PlanningResult` (updated plan + one `ExperimentProposal` or `NO_PROPOSAL`) | `PROPOSE`, `NO_PROPOSAL` |
| 5 | Policy Validator | Yuanke | `ExperimentProposal` + `CampaignState` + `PlatformPolicy` → `PolicyDecision`; reserves budget atomically before submission | `APPROVED`, `REJECTED` (replan), `DEFERRED` (wait) |
| 6 | Experiment Executor | Jiayu | `AuthorizedExperiment` → `ExecutionResult`; creates and monitors an idempotently identified job | `SUCCEEDED`, or failure (retry / fail) |
| 7 | Result Processor | Yuanke | `ExecutionResult` + k6 output (+ optional Prometheus) → `ExperimentEvidence` (execution status, measurement validity, SLO result, artifact references) | `VALID`, `INVALID` (retry / replan) |
| 8 | Result Analysis Agent | Yuanke | `AnalysisContext` (validated evidence) → `AnalysisResult` (findings citing experiment IDs, unverified hypotheses, uncertainties, next-step advice, critic feedback) | |
| 9 | Coordinator Stop Evaluator | Saumya | campaign state + estimate → `StopDecision` | `CONTINUE` (to step 4), `STOP` (to step 10) |
| 10 | Final Report | Saumya | stored evidence and analyses → `FinalReport` (evidence, estimate, uncertainty, limits) | |

Full field definitions: [contracts.md](contracts.md). States and transitions: [coordinator.md](coordinator.md).

## 3. Branches and failure paths

| Branch | Trigger | What happens | Bound |
|---|---|---|---|
| Clarify | Understanding `INCOMPLETE`, or validator `BLOCKED` | Questions go to the user; the answer re-enters step 2 | none (waits for the user) |
| Terminate | Understanding `UNSUPPORTED`, or validator `REJECTED` | Campaign ends as `rejected`; nothing was deployed | |
| No proposal | Planner returns `NO_PROPOSAL` | Stop Evaluator stops with `NO_PROPOSAL` | |
| Replan | Policy `REJECTED` (a limit is broken) | The planner gets the violations and proposes again | `max_replans` (3) in a row, then the Stop Evaluator stops with `FAILURE` |
| Wait | Policy `DEFERRED` (capacity busy) | Campaign is queued and re-checked after `retry_after_s` | campaign runtime limit |
| Job retry / fail | Execution `FAILED` or `TIMED_OUT` for infrastructure reasons | Same experiment, new attempt (new `execution_id`), re-admitted by the Policy Validator | `max_execution_attempts` (2), then the experiment fails and the Stop Evaluator decides |
| Invalid metrics | Evidence `INVALID` | Retryable reasons (e.g. too few samples, transient error): retry as above. Otherwise (e.g. generator-limited): replan with the reason | as above |
| Agent or tool timeout | Model or tool call exceeds its timeout | Bounded retry with backoff | 2 retries, then the campaign fails cleanly |
| Cancellation | User stop or admin kill switch | Supervisor cancels jobs and tears down; Stop Evaluator records `CANCELLED` | |

**Three separate outcomes.** Execution success ≠ valid measurement ≠ SLO pass. An execution can succeed while its measurement is invalid (for example generator-limited), and a valid measurement can fail the SLO. That failure is the result being sought, not an error.

**Independent target authorization.** The Request Validator checks that the target is allowed. The Executor checks again before every launch: the target URL must belong to the campaign's own deployment, and the image must still be allowed by the platform policy.

## 4. Stop Evaluator rules

Deterministic, checked in this order after every analysis, and whenever planning returns `NO_PROPOSAL`, a replan or retry limit is reached, or cancellation is requested.

| Order | Rule | Decision | Final status |
|---|---|---|---|
| 1 | Stop requested (user or kill switch) | `STOP: CANCELLED` | `stopped` |
| 2 | Repeated failure: replan limit reached, an experiment failed all attempts twice in a row, or an unrecoverable error | `STOP: FAILURE` | `failed` |
| 3 | Precision reached: for capacity, `(upper − lower) / lower ≤ objective.precision` with at least `min_valid_experiments` valid experiments | `STOP: PRECISION_REACHED` | `completed` |
| 4 | Objective covered: for characterization, every requested load level has valid evidence | `STOP: OBJECTIVE_COVERED` | `completed` |
| 5 | Planner returned `NO_PROPOSAL` | `STOP: NO_PROPOSAL` | `completed` |
| 6 | Budget: any budget line cannot cover the smallest possible next experiment | `STOP: BUDGET_EXHAUSTED` | `budget_exhausted` |
| 7 | Otherwise | `CONTINUE` | |

The capacity estimate used in rule 3 is computed deterministically from valid evidence (`tools/computation`), not taken from the Analysis Agent.

## 5. Where the PDF maps in the other documents

| PDF element | Document |
|---|---|
| Coordinator owns transitions; Stop Evaluator; Final Report | [coordinator.md](coordinator.md) |
| Typed contracts and outcomes | [contracts.md](contracts.md) |
| Evidence Store (PostgreSQL + GCS) | [database.md](database.md), [dataflow.md](dataflow.md) |
| Read-only tools (SQL, metrics, optimization, RAG, MCP); agents | [agents.md](agents.md) |
| Executor, k6, Docker/GKE, optional Prometheus, validity | [execution.md](execution.md) |
| Clarification, approval, monitoring, report screens | [user-interaction.md](user-interaction.md), [api.md](api.md) |
