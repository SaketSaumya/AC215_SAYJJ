# Campaign Workflow

This is the end-to-end flow every other design document follows. The source of truth is the team's diagram ([ATLAS_Workflow_Parallel.webp](../reference/ATLAS_Workflow_Parallel.webp), 2026-10-13). It replaces the sequential flow of the earlier [workflow PDF](../reference/ATLAS_Complete_Workflow.pdf); the PDF still defines the branch outcomes and failure paths. Component details come from the team's design document (2026-10-12). Open points are in [open-issues.md](open-issues.md).

![ATLAS end-to-end campaign workflow](../reference/ATLAS_Workflow_Parallel.webp)

**Local milestone update (2026-10-16).** As implemented by Remi and Akul: one request can resolve into several campaigns (one `CampaignSpec` each, shared target and total budget); the user approves the request once and the coordinator starts one campaign per spec. Targets are `docker_image` (provisioned with **Docker Compose**) or `endpoint` (already running; provisioning is skipped). Manifest validation is the Provisioning Worker's `authorize`. See [lld/request.md](lld/request.md) and [lld/provisioning.md](lld/provisioning.md).

**Request contract.** The user specifies **what** to investigate (intent, Docker image, constraints); ATLAS decides **how**. User-specified settings, including the service configuration (CPU, memory, replicas, port), take precedence over agent choices within the platform limits.

## 1. The flow

The Coordinator owns all transitions. The arrows show workflow order, not direct calls between agents.

```mermaid
flowchart TB
    S1["1. Campaign Request<br/>intent + Docker image + constraints"]
    S2["2. Request Understanding Agent<br/>interpret and resolve request"]
    S3["3. Request Validator<br/>schema, scope, authorization"]
    AP["User approval<br/>spec and limits"]
    S4["4. Coordinator<br/>start parallel work"]
    subgraph A["Branch A: experiment"]
        S5["5. Experiment Planning Agent<br/>design workload and experiment"]
        S6["6. Policy Validator<br/>validate and authorize experiment"]
    end
    subgraph B["Branch B: service under test"]
        S7["7. Provisioning Agent<br/>generate Deployment + Service YAML"]
        MV["7b. Manifest validation<br/>(owner TBD)"]
        S8["8. Provisioning Worker<br/>apply approved YAML; wait for readiness"]
    end
    S9["9. Coordinator<br/>wait for BOTH results"]
    S10["10. Experiment Executor<br/>run authorized k6 workload against ready service"]
    CL["Cleanup<br/>worker removes the deployment"]
    S11["11. Result Processor<br/>metrics, SLO, validity, persistence"]
    S12["12. Result Analysis Agent<br/>findings and feedback"]
    S13{"13. Coordinator<br/>evaluate stop / continue:<br/>budget, precision, cancellation, failure"}
    S14["14. Final Report<br/>evidence, uncertainty, limits"]
    ES[("Evidence Store<br/>PostgreSQL: state, summaries, decisions<br/>GCS: raw metrics, logs, artifacts")]

    S1 --> S2 --> S3 --> AP --> S4
    S4 --> S5 --> S6 -- "authorized experiment" --> S9
    S4 --> S7 -- "via Coordinator" --> MV --> S8 -- "READY + service endpoint" --> S9
    S9 --> S10 --> CL --> S11 --> S12 --> S13
    S11 -. "persist" .-> ES
    ES -. "read" .-> S12
    S13 -- "CONTINUE" --> S4
    S13 -- "STOP" --> S14
```

Notes from the diagram:

1. **CPU and memory are available to provisioning independently of the current planning run.** Branch B never waits for branch A. In round 1, the configuration is the campaign's (the user's values, or documented defaults within the environment constraints). The planner may request a different configuration for later rounds ([§3](#3-service-configuration)).
2. **The Coordinator asks the worker to clean up after each experiment, or after a failure.**
3. **Coordinator boxes are activities of the same component.**
4. **Manifest validation is required before deployment; its owner is still TBD** ([open issue 3](open-issues.md#3-who-validates-and-authorizes-manifests)).

The diagram does not show the user approval step or the clarification loops. The docs keep both: approval was confirmed on 2026-10-11, and clarification comes from the team design ([open issue 11](open-issues.md#11-user-approval-is-not-in-the-diagram)).

**Control rules.**
1. The Coordinator owns every campaign transition and invokes every agent and harness component.
2. Agents never call each other, never submit experiments and never change infrastructure.
3. Agent tools are read-only: experiment evidence (SQL), computation, infrastructure inspection, and optionally knowledge retrieval (RAG) and MCP.
4. Privileged actions (deploying, running load, deleting) go only from the Coordinator to the Harness, with a Harness-issued authorization.
5. The Coordinator owns campaign state; Harness components own their operation state. Both persist transitions.

## 2. Steps and contracts

| # | Step | Owner | Input → output | Outcomes |
|---|---|---|---|---|
| 1 | Campaign Request | API (Saumya) | user input → `CampaignRequest` | |
| 2 | Request Understanding Agent | Jiaqing (Remi) | `CampaignRequest` (+ `RequestDraft`) → `RequestUnderstandingResult` | `RESOLVED`, `INCOMPLETE` (ask; at most 3 rounds), `UNSUPPORTED` |
| 3 | Request Validator | Jiaqing (Remi) | `CampaignSpec` → `CampaignValidationResult` | `ACCEPTED`, `BLOCKED` (ask user), `REJECTED` (terminate) |
| — | User approval | Saumya | accepted spec → approved spec version | approve, or decline |
| 4 | Start parallel work | Coordinator (Saumya) | campaign → `PlanningContext` and `ProvisioningContext` | both branches start |
| 5 | Experiment Planning Agent | Lareina (Jiayu) | `PlanningContext` → `PlanningResult` | `PROPOSE` (`ExperimentSpec`: workload and experiment), `STOP`, `FAILED` |
| 6 | Policy Validator | Yuanke | `PolicyCheckInput` → `PolicyDecision` (+ `AuthorizedPlan`) | `APPROVED`, `REJECTED` (replan), `DEFERRED` (wait) |
| 7 | Provisioning Agent | Akul | `ProvisioningContext` → `ProvisioningResult` | `PROPOSE` (manifests), `INCOMPLETE`, `FAILED` |
| 7b | Manifest validation | **TBD** (proposed: Yuanke, using Akul's checks) | `ProvisioningResult` + `ProvisioningContext` → `DeploymentValidationResult` (+ `AuthorizedProvisioning`) | approved (service resources reserved), or rejected |
| 8 | Provisioning Worker | Akul | `AuthorizedProvisioning` → `ProvisioningWorkerResult` | `READY` (service endpoint), `FAILED` |
| 9 | Wait for both | Coordinator (Saumya) | authorized experiment + ready service | join |
| 10 | Experiment Executor | Lareina (Jiayu) | `AuthorizedPlan` + service endpoint → `ExecutionHandle`, `ExecutionRecord` | `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `CANCELLED` |
| — | Cleanup | Akul (on Coordinator request) | `ProvisioningWorkerResult` → removed | after every experiment and every failure |
| 11 | Result Processor | Yuanke | `ResultProcessingInput` → `ExperimentEvidence` (persisted) | quality `VALID`, `PARTIAL`, `INVALID` |
| 12 | Result Analysis Agent | Yuanke | `AnalysisContext` → `AnalysisResult` (`ExperimentFeedback`); reads the evidence store | |
| 13 | Evaluate stop or continue | Coordinator (Saumya) | campaign state + estimate → `StopDecision` | `CONTINUE` (to 4), `STOP` (to 14) |
| 14 | Final Report | Coordinator (Saumya) | evidence store → `FinalReport` | |

Field definitions: [contracts.md](contracts.md). Phases and transitions: [coordinator.md](coordinator.md).

## 3. Service configuration

| Setting | Decided by |
|---|---|
| Docker image, port | User (in the request). The Request Understanding Agent may find the port with the read-only `inspect_image_metadata` tool; the Request Validator rejects a spec without one |
| CPU, memory, replicas | **The user, if specified.** Otherwise documented defaults, resolved when the request is validated. The result is the campaign's *current service configuration*, which branch B uses every round |
| Changing the configuration | The planner may add `service_change` to a proposal (for example "try 2 CPUs"). After the Policy Validator approves it, it becomes the current configuration **from the next round on**, so branch B never waits for planning. Fields the user set can never change |
| Workload (rate, concurrency, duration, endpoint mix) | Planning Agent, per experiment, within the execution limits |
| Namespace, names, labels, deadlines | Coordinator and Harness (never an agent) |

Per-customer plans or contracts are out of scope: the platform policy is the only limit.

## 4. Joining the branches

| Branch A result | Branch B result | The Coordinator… |
|---|---|---|
| `APPROVED` | `READY` | runs the experiment (step 10) |
| `REJECTED` | any | replans branch A only; branch B keeps or continues its deployment, because the configuration does not depend on the plan |
| `DEFERRED` | any | waits and re-checks branch A after `retry_after_seconds`; a `READY` deployment is held, within the campaign runtime limit |
| `STOP` or `FAILED` from planning | any | cancels branch B, cleans up, goes to step 13 |
| `APPROVED` | `FAILED`, or manifests rejected | cleans up partial resources and retries branch B (bounded); the authorization stays valid until it expires |
| `APPROVED`, but the authorization expires before branch B is ready | waiting | releases the reservation and re-runs the Policy Validator |

## 5. Branches and failure paths

| Branch | Trigger | What happens | Bound |
|---|---|---|---|
| Ask the user | Understanding `INCOMPLETE`, or validator `BLOCKED` | Questions go to the user. The answer re-enters step 2 with the saved draft, which fills only the missing fields | 3 understanding rounds, then `UNSUPPORTED` |
| Terminate | Understanding `UNSUPPORTED`, or validator `REJECTED` | Campaign ends `FAILED` with reason `REQUEST_REJECTED`; nothing was deployed | |
| Replan | Policy `REJECTED`, or planning `FAILED` | Branch A runs again with the reasons | `max_replans` (3) in a row, then `FAILURE` |
| Wait | Policy `DEFERRED` | Branch A is re-checked later | campaign runtime limit |
| Provisioning failure | Agent `FAILED` or `INCOMPLETE`, manifests rejected, worker `FAILED` | Cleanup, then branch B retries | `max_provision_attempts` (2), then the round fails |
| Job failure | Run `FAILED` or `TIMED_OUT` for infrastructure reasons | Cleanup; the next attempt goes back through both branches (new authorization and a fresh deployment) | `max_run_attempts` (2), then the experiment fails |
| Invalid metrics | Evidence quality `INVALID` | Retryable issues (for example too few samples): retry as above. Others (for example generator-limited): replan with the issue | as above |
| Agent or tool timeout | Model or tool call exceeds its timeout | Bounded retry with backoff | 2 retries |
| Cancellation | User stop or admin kill switch | Supervisor cancels the job and cleans up; step 13 records `CANCELLED`; a partial report is still produced | |

**Three separate outcomes.** Execution success ≠ valid measurement ≠ SLO pass; each is its own field in `ExperimentEvidence`.

**Independent target authorization.** The target image is checked at request validation, again at manifest validation (it must equal the approved image), and again by the Executor at submission (the endpoint must be this round's `READY` deployment).

## 6. Stop rules (step 13)

The rules are deterministic and checked in order after every analysis. They are also checked when planning returns `STOP` or `FAILED`, when a retry or replan limit is reached, and when cancellation is requested.

| Order | Rule | Stop reason | Final status |
|---|---|---|---|
| 1 | Stop requested (user or kill switch) | `CANCELLED` | `CANCELLED` |
| 2 | Repeated failure: replan limit, two experiments in a row failed every attempt, or an unrecoverable error | `FAILURE` | `FAILED` |
| 3 | Capacity precision: `(upper − lower) / lower ≤ precision` with at least `min_valid_experiments` valid experiments | `OBJECTIVE_REACHED` | `FINISHED` |
| 4 | Characterization covered: every requested workload level has valid evidence | `OBJECTIVE_REACHED` | `FINISHED` |
| 5 | Planner returned `STOP` (`OBJECTIVE_REACHED`, `NO_FEASIBLE_EXPERIMENT`, `INSUFFICIENT_INFORMATION`) | the planner's reason | `FINISHED` |
| 6 | Any budget line cannot cover the smallest next experiment | `BUDGET_EXHAUSTED` | `FINISHED` |
| 7 | Otherwise | — | `CONTINUE` |

For capacity objectives, a planner `STOP: OBJECTIVE_REACHED` is accepted only if rule 3 also holds ([open issue 9](open-issues.md#9-planner-stop-vs-stop-evaluator)). The capacity estimate is computed deterministically from valid evidence.
