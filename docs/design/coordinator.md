# Coordinator and Supervisor

The Coordinator is a deterministic, stateful workflow orchestrator. It owns the campaign lifecycle and every transition. It builds the context for each component, starts the two parallel branches of each round and waits for both, persists campaign state, and evaluates stop or continue. In the [workflow diagram](workflow.md), every "ATLAS Coordinator" box is an activity of this one component. The Supervisor is independent of the workflow and can always stop work and clean up; where it runs is still open ([open issue 29](open-issues.md#29-four-container-runtime-integration-2026-10-13)). Rationale: [D5](decisions.md#d5-coordinator-as-a-postgres-backed-state-machine), [D6](decisions.md#d6-independent-supervisor-and-layered-kill-switch), [D19](decisions.md#d19-parallel-planning-and-provisioning).

Owner: Saumya Saket. Container: `coordinator-service` ([code-structure.md](code-structure.md)).

| Part | Folder | Notes |
|---|---|---|
| Public API | `src/coordinator-service/atlas_coordinator/api/` | FastAPI; router files per owner ([api.md](api.md#ownership)). Request handlers only record intent and read results; they never run campaign steps |
| Workflow runtime | `src/coordinator-service/atlas_coordinator/workflow/` | Background loop in the same container: phases, parallel join, stop rules, final report |
| Service clients | `src/coordinator-service/atlas_coordinator/clients/` | Typed HTTP clients for `agents-service` and `harness-service`; request and response bodies are the `shared/contracts` models |

Every arrow to an agent or harness component below is an internal HTTP call from these clients ([api.md §internal](api.md#internal-service-apis-draft)). Each call carries the campaign ID and an idempotency key (`run_id`, `deployment_id` or `(experiment_id, attempt)`), so retries after a timeout are safe.

**Update (2026-10-16).** The coordinator now uses the shared contracts for request understanding, validation and provisioning (`src/coordinator-service/README.md`):

- The conversation has a `session_id` (key of the `RequestDraft`) and every understanding or validation round a new `request_id`.
- One request can resolve into several specs. Approval runs `specs[0]` in this campaign and creates one linked campaign per other spec (same `session_id`, `related_campaign_ids`).
- Branch B calls the Provisioning Agent (`ProvisioningContext` → `ProvisioningResult`), then the worker's `authorize` (manifest validation), `deploy` and `get_status`, keyed by `campaign_id` + `deployment_id`; `cleanup` after every experiment. `endpoint` targets skip provisioning.

## 1. Inputs and outputs

| The Coordinator receives | From | It sends | To |
|---|---|---|---|
| `CampaignRequest`, answers, approval, stop | API | `CampaignRequest` (+ saved `RequestDraft`) | Request Understanding Agent |
| `RequestUnderstandingResult` | Request Understanding Agent | `CampaignSpec` | Request Validator |
| `CampaignValidationResult` | Request Validator | `PlanningContext` (branch A) | Experiment Planning Agent |
| `PlanningResult` | Planning Agent | `PolicyCheckInput` | Policy Validator |
| `PolicyDecision` (+ `AuthorizedPlan`) | Policy Validator | `ProvisioningContext` (branch B) | Provisioning Agent |
| `ProvisioningResult` (manifests) | Provisioning Agent | proposal + context | Manifest validation (owner TBD) |
| `DeploymentValidationResult` (+ `AuthorizedProvisioning`) | Manifest validation | `AuthorizedProvisioning` | Provisioning Worker |
| `ProvisioningWorkerResult` (READY + endpoint) | Provisioning Worker | `AuthorizedPlan` + endpoint | Experiment Executor |
| `ExecutionHandle`, `ExecutionRecord` | Executor | cleanup request | Provisioning Worker |
| `ExperimentEvidence` | Result Processor | `ResultProcessingInput` | Result Processor |
| `AnalysisResult` | Result Analysis Agent | `AnalysisContext` | Result Analysis Agent |
| | | campaign updates, `FinalReport` | API and UI (through the database) |

## 2. Campaign phases

`CampaignState.status` is the team's coarse status (`ACTIVE`, `FINISHED`, `FAILED`, `CANCELLED`). The Coordinator also keeps a detailed `phase`, and inside `PREPARING` a `RoundState` with the progress of both branches.

```mermaid
stateDiagram-v2
    [*] --> UNDERSTANDING: POST /campaigns
    UNDERSTANDING --> NEEDS_INPUT: INCOMPLETE
    NEEDS_INPUT --> UNDERSTANDING: user answers
    UNDERSTANDING --> DONE: UNSUPPORTED (FAILED)
    UNDERSTANDING --> VALIDATING: RESOLVED
    VALIDATING --> NEEDS_INPUT: BLOCKED
    VALIDATING --> DONE: REJECTED (FAILED)
    VALIDATING --> AWAITING_APPROVAL: ACCEPTED
    AWAITING_APPROVAL --> PREPARING: approve (start parallel work)
    AWAITING_APPROVAL --> DONE: decline (CANCELLED)
    state PREPARING {
        state "Branch A" as A {
            [*] --> PLANNING
            PLANNING --> POLICY_CHECK: PROPOSE
            POLICY_CHECK --> PLANNING: REJECTED, replan
            POLICY_CHECK --> DEFERRED: DEFERRED
            DEFERRED --> POLICY_CHECK: retry time reached
            POLICY_CHECK --> AUTHORIZED: APPROVED
        }
        --
        state "Branch B" as B {
            [*] --> GENERATING
            GENERATING --> VALIDATING_MANIFESTS: PROPOSE
            VALIDATING_MANIFESTS --> DEPLOYING: approved
            DEPLOYING --> READY: READY
            DEPLOYING --> GENERATING: FAILED, retry
            VALIDATING_MANIFESTS --> GENERATING: rejected, retry
        }
    }
    PREPARING --> EXECUTING: AUTHORIZED and READY (wait for both)
    PREPARING --> CLEANING_UP: planning STOP / FAILED, or branch limits reached
    EXECUTING --> CLEANING_UP: run final
    CLEANING_UP --> PROCESSING: run finished
    CLEANING_UP --> PREPARING: retry (attempts left)
    CLEANING_UP --> EVALUATING: no run (planning stopped or failed)
    PROCESSING --> ANALYZING: VALID or PARTIAL
    PROCESSING --> PREPARING: INVALID, retry or replan
    ANALYZING --> EVALUATING
    EVALUATING --> PREPARING: CONTINUE (next round)
    EVALUATING --> REPORTING: STOP
    REPORTING --> DONE
    DONE --> [*]
```

Not drawn: a stop request or deadline moves any active phase to `CLEANING_UP` (when something is deployed) and then to `REPORTING` with stop reason `CANCELLED`. An unrecoverable error does the same with `FAILURE`. `DONE` sets the final `status` from the stop reason.

| Phase kind | Phases | `status` |
|---|---|---|
| Coordinator works on it | `UNDERSTANDING`, `VALIDATING`, `PREPARING`, `EXECUTING`, `CLEANING_UP`, `PROCESSING`, `ANALYZING`, `EVALUATING`, `REPORTING` | `ACTIVE` |
| Waiting for the user | `NEEDS_INPUT`, `AWAITING_APPROVAL` | `ACTIVE` |
| Done | `DONE` | `FINISHED` (`OBJECTIVE_REACHED`, `BUDGET_EXHAUSTED`, `NO_FEASIBLE_EXPERIMENT`, `INSUFFICIENT_INFORMATION`), `FAILED` (`FAILURE`, `REQUEST_REJECTED`), `CANCELLED` |

Experiment status (`PROPOSED` … `CANCELLED`), deployment status and run status (`ExecutionStatus`) are owned by the Harness; the Coordinator reads them.

## 3. What each step does

One step = one handler call for the current phase, then one commit.

| Phase | Step | Next |
|---|---|---|
| `UNDERSTANDING` | Load the `RequestDraft`; build `CampaignRequest` (round n) → **Request Understanding Agent**. Save the draft, questions or spec | `VALIDATING` / `NEEDS_INPUT` / `DONE` |
| `VALIDATING` | **Request Validator** → save the result on a new spec version (defaults fill unset service fields) | `AWAITING_APPROVAL` / `NEEDS_INPUT` / `DONE` |
| `AWAITING_APPROVAL` | On approval: create the namespace (`ResourceQuota`, `NetworkPolicy`), set `current_service` from the approved spec, start round 1 | `PREPARING` |
| `PREPARING` | **Start parallel work**: create a `RoundState`. Each step advances whichever branches can move, concurrently (`asyncio.gather`). **Branch A:** **Planning Agent** → **Policy Validator** (re-checked after `retry_after_seconds` while deferred). **Branch B:** **Provisioning Agent** (`ProvisioningContext` with `current_service`) → **manifest validation** (reserves the service's resources) → **Provisioning Worker** `deploy`, polled until `READY`. **Wait for both**: when A is `AUTHORIZED` and B is `READY`, move on. Join rules: [workflow.md §4](workflow.md#4-joining-the-branches) | `EXECUTING` / `CLEANING_UP` |
| `EXECUTING` | Check the stop flag and the authorization expiry (if expired: release and re-run the Policy Validator). First visit: **Executor** `submit(plan, endpoint, idempotency_key=run_id)`. Then `get_status` every 5 s; on a final status, `get_result` | `CLEANING_UP` |
| `CLEANING_UP` | **Provisioning Worker** `cleanup` (after every experiment and every failure). Commit actual usage; release the rest of both reservations. If an approved `service_change` exists, it becomes `current_service` for the next round | `PROCESSING` / `PREPARING` (retry) / `EVALUATING` |
| `PROCESSING` | **Result Processor** → evidence (persisted by the processor) | `ANALYZING` / `PREPARING` (retry or replan) |
| `ANALYZING` | Compute the deterministic `Estimate`; **Result Analysis Agent** (it reads the evidence store itself); check referenced IDs; store the feedback on the experiment | `EVALUATING` |
| `EVALUATING` | **Evaluate stop or continue** ([workflow.md §6](workflow.md#6-stop-rules-step-13)); save the `StopDecision` | `PREPARING` (next round) / `REPORTING` |
| `REPORTING` | Make sure nothing is deployed; build and save the `FinalReport`; delete the namespace | `DONE` |

**Failure counters** are stored on the campaign:
- `consecutive_replans` is reset on `APPROVED`;
- `consecutive_failed_experiments` is reset by `VALID` evidence;
- `provision_attempt` is counted per round, `run attempt` per experiment.

## 4. The step loop

```python
# src/coordinator-service/atlas_coordinator/workflow/loop.py (simplified)
async def run_forever(worker_id: str):
    while not shutting_down:
        campaign = claim_next(worker_id)                      # one short transaction
        if campaign is None:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            continue
        try:
            if campaign.stop_requested_at and campaign.phase not in (CLEANING_UP, REPORTING, DONE):
                outcome = StepOutcome.stop(StopReason.CANCELLED)   # cleanup first, then report
            else:
                async with lease_heartbeat(campaign, worker_id):
                    outcome = await HANDLERS[campaign.phase](campaign)
            commit_step(campaign, outcome)                    # phase, round state, outputs, events
        except StaleCampaign:
            pass
        except TransientError as error:
            schedule_retry(campaign, error)                   # 2 retries with backoff
        except Exception as error:
            fail_campaign(campaign, error)                    # cleanup, then REPORTING with FAILURE
        finally:
            release_lease(campaign, worker_id)

# PREPARING advances both branches in one step
async def prepare(campaign):
    round = campaign.round
    # each branch makes HTTP calls: branch A to agents-service (planning) then harness-service
    # (policy); branch B to agents-service (provisioning) then harness-service (validate, deploy)
    await asyncio.gather(advance_branch_a(round), advance_branch_b(round))
    if round.planning == "AUTHORIZED" and round.provisioning == "READY":
        return StepOutcome.to(EXECUTING)
    return StepOutcome.stay(next_run_at=earliest_wakeup(round))   # e.g. readiness poll, deferral
```

A Coordinator claims a campaign with `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED)`. The query sets a 60-second lease and picks only working phases whose `next_run_at` has passed.

| Property | How it is achieved |
|---|---|
| One process per campaign | Lease plus `SKIP LOCKED`; the commit checks `row_version` |
| Survives a crash | All state, including `RoundState`, is in Postgres; an expired lease lets another Coordinator resume both branches |
| Safe to repeat | `decide` is idempotent on `(experiment_id, attempt)`, and manifest validation on `deployment_id`; object names derive from `deployment_id` and `run_id`; `submit` uses `idempotency_key = run_id`; `process` is keyed on `run_id`; `cleanup` succeeds when objects are gone |
| Never blocks | Deployments and runs are submitted to `harness-service` and polled via `next_run_at`; HTTP calls to agents and harness time out before the lease |
| Scales out | More `coordinator-service` replicas share work; `agents-service` and `harness-service` scale separately |
| Audit trail | Each transition appends `campaign_events`; every contract is stored |

## 5. Supervisor

**Placement is open** ([open issue 29](open-issues.md#29-four-container-runtime-integration-2026-10-13)). It must keep working when the coordinator workflow is unavailable, without silently adding a fifth application container. Cancelling runs and deleting deployments are `harness-service` operations, because only the harness holds Kubernetes credentials. Its checks, every 2 seconds:

| Check | Action |
|---|---|
| Stop requested on an active campaign | Cancel the run, call `ProvisioningWorker.cleanup`, release both reservations, hand the campaign to `REPORTING` with `CANCELLED` (partial report) |
| Admin kill switch off | Stop every active campaign; the Policy Validator and manifest validation also refuse new work |
| Runs past their deadline | Cancel; `TIMED_OUT` |
| Reservations past `expires_at` with nothing started | Release |
| Deployments `READY` for longer than `max_idle_deployment_seconds` without a run | Clean up (protects capacity while branch A is deferred) |
| Campaigns past `max_campaign_runtime_seconds` | Stop with reason `deadline` |
| Expired leases | Clear |
| Orphans: Kubernetes objects labeled with a finished or unknown campaign or deployment | `ProvisioningWorker.cleanup_orphans`; delete leftover k6 Jobs |
| Expired sessions | Revoke |

## 6. Kill switch layers

| Layer | Trigger | Effect | Works if |
|---|---|---|---|
| User stop | `POST /campaigns/{id}/stop` | Stop flag and event written immediately | API and DB up |
| Coordinator check | Before every step, deployment and submission | No new deployment or run after a stop | a Coordinator is running |
| Supervisor | Every 2 s | Cancels jobs, removes deployments, releases budget | the Supervisor is running |
| Admin kill switch | `PUT /admin/kill-switch` | No new deployments or runs anywhere; all campaigns stopped | the Supervisor is running |
| Self-limiting load | Built into every run | k6 fixed duration and abort thresholds; Job `activeDeadlineSeconds`; namespace ResourceQuota | always |

## 7. Failure scenarios

| Scenario | What happens |
|---|---|
| A Coordinator crashes during `PREPARING` | The `RoundState` and the Kubernetes object names are saved, so a new Coordinator resumes both branches where they were |
| Planning stops while the deployment is coming up | Branch B is cancelled and cleaned up; the round goes to `EVALUATING` |
| Branch A is deferred for a long time | The deployment waits as `READY`; the Supervisor cleans it up after `max_idle_deployment_seconds`, and branch B re-provisions when A is approved |
| Provisioning is slower than the experiment authorization | The Coordinator releases the expired reservation and re-runs the Policy Validator before submitting |
| Manifests rejected or the target never becomes ready | Cleanup, branch B retries; after `max_provision_attempts` the round fails |
| The load generator is the bottleneck | Evidence `INVALID` with `generator_limited`; the planner replans |
| Vertex AI is unavailable | Bounded retry, then `FAILURE`: cleanup and a partial report |
| Token budget used up | The model callback blocks the call; stop with `BUDGET_EXHAUSTED` |
