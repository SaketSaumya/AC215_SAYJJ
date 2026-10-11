# Coordinator and Supervisor

The Coordinator is the deterministic, stateful orchestrator of every campaign. Following the decided [workflow](workflow.md), it **owns every campaign transition and invokes all agents**. Privileged actions go only from the Coordinator to the Harness. The Harness owns the experiment execution state, and both persist their transitions. The Supervisor is a separate process that can always stop work, whatever the Coordinator is doing. Rationale: [D5](decisions.md#d5-coordinator-as-a-postgres-backed-state-machine) and [D6](decisions.md#d6-independent-supervisor-and-layered-kill-switch).

Owner: Saumya Saket. Code: `atlas/coordinator/`.

## 1. Campaign state machine

The numbers in brackets are the workflow steps.

```mermaid
stateDiagram-v2
    [*] --> UNDERSTANDING: [1] POST /campaigns
    UNDERSTANDING --> NEEDS_CLARIFICATION: [2] INCOMPLETE
    UNDERSTANDING --> REJECTED: [2] UNSUPPORTED
    UNDERSTANDING --> VALIDATING: [2] RESOLVED
    VALIDATING --> NEEDS_CLARIFICATION: [3] BLOCKED
    VALIDATING --> REJECTED: [3] REJECTED
    VALIDATING --> AWAITING_APPROVAL: [3] ACCEPTED
    NEEDS_CLARIFICATION --> UNDERSTANDING: user answers
    AWAITING_APPROVAL --> PROVISIONING: user approves
    AWAITING_APPROVAL --> STOPPED: user declines
    PROVISIONING --> PLANNING: target ready
    PROVISIONING --> TEARING_DOWN: not ready (FAILURE)
    PLANNING --> POLICY_CHECK: [4] PROPOSE
    PLANNING --> EVALUATING: [4] NO_PROPOSAL
    POLICY_CHECK --> EXECUTING: [5] APPROVED
    POLICY_CHECK --> PLANNING: [5] REJECTED, replan
    POLICY_CHECK --> QUEUED: [5] DEFERRED
    QUEUED --> POLICY_CHECK: retry time reached
    POLICY_CHECK --> EVALUATING: no budget or replan limit
    EXECUTING --> PROCESSING: [6] execution final
    EXECUTING --> POLICY_CHECK: [6] job failure, retry
    PROCESSING --> ANALYZING: [7] VALID
    PROCESSING --> POLICY_CHECK: [7] INVALID, retry
    PROCESSING --> PLANNING: [7] INVALID, replan
    PROCESSING --> EVALUATING: [6] job failed all attempts
    ANALYZING --> EVALUATING: [8] AnalysisResult
    EVALUATING --> PLANNING: [9] CONTINUE
    EVALUATING --> TEARING_DOWN: [9] STOP
    TEARING_DOWN --> REPORTING
    REPORTING --> COMPLETED: [10]
    REPORTING --> BUDGET_EXHAUSTED: [10]
    REPORTING --> STOPPED: [10]
    REPORTING --> FAILED: [10]
    COMPLETED --> [*]
    BUDGET_EXHAUSTED --> [*]
    STOPPED --> [*]
    FAILED --> [*]
    REJECTED --> [*]
```

Not drawn, to keep the diagram readable:

- A stop request (cancellation) or a deadline moves any active state to `TEARING_DOWN` with reason `CANCELLED`.
- An unrecoverable error in any step moves it to `TEARING_DOWN` with reason `FAILURE`.
- `campaigns.stop_reason` records why the campaign stopped while teardown and reporting run.

| Kind | States |
|---|---|
| Coordinator works on it | `UNDERSTANDING`, `VALIDATING`, `PROVISIONING`, `PLANNING`, `POLICY_CHECK`, `QUEUED` (after `next_run_at`), `EXECUTING`, `PROCESSING`, `ANALYZING`, `EVALUATING`, `TEARING_DOWN`, `REPORTING` |
| Waiting for the user | `NEEDS_CLARIFICATION`, `AWAITING_APPROVAL` |
| Final | `COMPLETED`, `BUDGET_EXHAUSTED`, `STOPPED`, `REJECTED`, `FAILED` |

| Stop reason | Final status |
|---|---|
| `PRECISION_REACHED`, `OBJECTIVE_COVERED`, `NO_PROPOSAL` | `COMPLETED` |
| `BUDGET_EXHAUSTED` | `BUDGET_EXHAUSTED` |
| `CANCELLED` | `STOPPED` |
| `FAILURE` | `FAILED` |

### Execution states (owned by the Harness)

```mermaid
stateDiagram-v2
    [*] --> SUBMITTED: executor.submit (idempotent on execution_id)
    SUBMITTED --> RUNNING
    RUNNING --> SUCCEEDED
    RUNNING --> FAILED
    RUNNING --> TIMED_OUT: past deadline
    SUBMITTED --> CANCELLED: stop
    RUNNING --> CANCELLED: stop
    SUCCEEDED --> [*]
    FAILED --> [*]
    TIMED_OUT --> [*]
    CANCELLED --> [*]
```

A retry never reuses an execution: it creates a new `execution_id` (attempt + 1) for the same experiment, admitted again by the Policy Validator.

## 2. What each step does

One step = one call of the handler for the campaign's current state, followed by one commit of the campaign transition.

| State | Step | Next state |
|---|---|---|
| `UNDERSTANDING` | Build a `CampaignRequest` (intent, `partial_spec`, messages, previous issues) → **Request Understanding Agent**. Save a new spec version (if resolved) or the agent's questions | `VALIDATING` / `NEEDS_CLARIFICATION` / `REJECTED` |
| `VALIDATING` | **Request Validator** with the platform policy and `partial_spec`. Save the result on the spec version | `AWAITING_APPROVAL` (ACCEPTED) / `NEEDS_CLARIFICATION` (BLOCKED: errors become questions) / `REJECTED` |
| `AWAITING_APPROVAL` | Waits for `POST /approve` or `/decline` | `PROVISIONING` / `STOPPED` |
| `PROVISIONING` | First time: build the `ProvisioningSpec` → **Provisioning Worker** `provision`. Later steps: `poll` until `READY`, or until `readiness_timeout_s` is exceeded | `PLANNING` / `TEARING_DOWN` (FAILURE) |
| `PLANNING` | Build a `PlanningContext` (spec, campaign plan, validated evidence, invalid summaries, critic feedback and next steps from the last analysis, policy rejection if replanning, remaining budget) → **Planning Agent**. Save the plan and proposal; create the `experiments` row | `POLICY_CHECK` / `EVALUATING` (NO_PROPOSAL) |
| `POLICY_CHECK` | Load `CampaignState` and `PlatformState` → **Policy Validator** `decide(proposal, attempt, …)`. It persists the decision and reserves budget atomically | `EXECUTING` (APPROVED) / `PLANNING` (REJECTED, replans left) / `QUEUED` (DEFERRED; `next_run_at = now + retry_after_s`) / `EVALUATING` (budget violation or replan limit) |
| `EXECUTING` | Check the stop flag and `approved_spec_version`; optionally `reset` the target; **Executor** `submit` (first visit), then `monitor` on later visits, with `next_run_at = now + 5 s` while running. On a final status: commit the runtime reservation with actual usage | `PROCESSING` (final) / `POLICY_CHECK` (retryable failure, attempts left) |
| `PROCESSING` | **Result Processor** `process` → `ExperimentEvidence` (persisted by the processor) | `ANALYZING` (VALID) / `POLICY_CHECK` (INVALID and retryable, attempts left) / `PLANNING` (INVALID, not retryable: replan with the reason) / `EVALUATING` (failed after all attempts) |
| `ANALYZING` | Compute the deterministic `Estimate` from valid evidence; build an `AnalysisContext` → **Analysis Agent**. Check that cited experiment IDs exist; save the analysis | `EVALUATING` |
| `EVALUATING` | **Stop Evaluator** (deterministic; rules in [workflow.md §4](workflow.md#4-stop-evaluator-rules)). Save the `StopDecision` | `PLANNING` (CONTINUE, iteration + 1) / `TEARING_DOWN` (STOP) |
| `TEARING_DOWN` | Cancel any running execution, **Provisioning Worker** `teardown`, release open reservations | `REPORTING` |
| `REPORTING` | Build the `FinalReport` from the evidence store and the last analysis; save it | final status from the stop reason |

**Counters for bounded failure paths.** These are stored on the campaign and passed to the Stop Evaluator:
- `consecutive_replans` is reset on APPROVED.
- `consecutive_failed_experiments` is reset when an experiment yields VALID evidence.
- `attempt` is counted per experiment.

## 3. The step loop

```python
# atlas/coordinator/loop.py (simplified)
async def run_forever(worker_id: str):
    while not shutting_down:
        campaign = claim_next(worker_id)          # one short transaction
        if campaign is None:
            await asyncio.sleep(POLL_INTERVAL_S)
            continue
        try:
            if campaign.stop_requested_at and campaign.status not in (TEARING_DOWN, REPORTING):
                outcome = StepOutcome.stop(StopReason.CANCELLED)
            else:
                handler = HANDLERS[campaign.status]
                async with lease_heartbeat(campaign, worker_id):   # renews the lease during long calls
                    outcome = await handler(campaign)              # calls agents and harness
            commit_step(campaign, outcome)        # agent outputs + new status + events + row_version check
        except StaleCampaign:
            pass                                  # another process changed it; it will be re-claimed
        except TransientError as error:
            schedule_retry(campaign, error)       # bounded: 2 retries with backoff via next_run_at
        except Exception as error:
            fail_campaign(campaign, error)        # TEARING_DOWN with reason FAILURE
        finally:
            release_lease(campaign, worker_id)
```

**Claiming a campaign.**

```sql
UPDATE campaigns SET lease_owner = :worker, lease_expires_at = now() + interval '60 seconds'
WHERE id = (
  SELECT id FROM campaigns
  WHERE status IN (:active_statuses)
    AND next_run_at <= now()
    AND (lease_owner IS NULL OR lease_expires_at < now())
  ORDER BY next_run_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
RETURNING *;
```

**Properties.**

| Property | How it is achieved |
|---|---|
| One process per campaign at a time | Lease plus `SKIP LOCKED`; the commit checks `row_version` |
| Survives a crash | All state is in Postgres; an expired lease lets another coordinator resume the same step |
| Steps can be repeated safely | `decide` is idempotent on `(proposal_id, attempt)`, `submit` on `execution_id`, `provision` on `deployment_id`, `process` on `execution_id`; `teardown` and `cancel` tolerate repeats; agent outputs are written only at commit |
| Never blocks on long work | Executions and readiness are polled through `next_run_at`; agent calls are bounded by timeouts shorter than the lease |
| Fair across campaigns | Ordered by `next_run_at`; waiting states are never claimed |
| Scales out | Run more `coordinator` replicas; they share work through the claim query |
| Full audit trail | Each transition appends `campaign_events`; every contract output is stored |

**Failures inside a step** (from the workflow's failure paths).
- **Agent or tool timeout, or a transient error** (Vertex AI 429 or 5xx, Docker API timeout): bounded retry, 2 retries with exponential backoff.
- **Agent output that fails Pydantic validation, or cites unknown experiment IDs:** one re-ask with the error, then treated as a timeout.
- **Invalid proposal** (policy REJECTED): replan, up to `max_replans` in a row.
- **Job failure:** retry up to `max_execution_attempts`, then the experiment fails.
- **Permanent error:** `TEARING_DOWN` with reason `FAILURE`.

## 4. Supervisor

A single `supervisor` process runs these checks every 2 seconds, each in its own short transaction.

| Check | Action |
|---|---|
| Campaigns with `stop_requested_at` that are still active | Cancel active executions through the executor; tear down the deployment; release reservations; set `stop_reason = CANCELLED` and hand the campaign to `REPORTING`, so a partial report is still produced. This works even while a coordinator holds the lease: the coordinator's commit then fails its `row_version` check |
| Admin kill switch off (`platform_settings.launches_enabled = false`) | Every active campaign gets `stop_requested_at` with reason `kill_switch`. The Policy Validator rejects new launches on its own as well |
| Executions past their deadline | Cancel; mark `TIMED_OUT` |
| Campaigns past `max_campaign_runtime_s` | Stop with reason `deadline` |
| Expired leases | Clear `lease_owner` so another coordinator can claim the campaign |
| Orphans: containers or GKE objects labeled with a campaign that is final or missing | Delete them (`ProvisioningWorker.cleanup_orphans`, executor cleanup) |
| Expired sessions | Mark them revoked |

## 5. Kill switch: layers

| Layer | Trigger | Effect | Works if… |
|---|---|---|---|
| 1. User stop | `POST /campaigns/{id}/stop` | The API writes `stop_requested_at` and an event; it returns immediately | the API and DB are up |
| 2. Coordinator check | Before every step and every submission | No new execution is submitted after a stop; the Stop Evaluator records `CANCELLED` | a coordinator is running |
| 3. Supervisor | Every 2 seconds | Cancels running jobs, tears down, releases budget | the supervisor is running, even if coordinators are stuck or down |
| 4. Admin kill switch | `PUT /admin/kill-switch` | Policy Validator rejects all launches; Supervisor stops all campaigns | the supervisor is running |
| 5. Self-limiting load | Built into each job | k6 runs for a fixed duration with abort thresholds; containers have a stop timeout; GKE Jobs have `activeDeadlineSeconds` | always, even if every ATLAS process is down |

## 6. Failure scenarios

| Scenario | What happens |
|---|---|
| A coordinator crashes in the middle of `EXECUTING` | k6 keeps running within its own limits. The lease expires after 60 s, and another coordinator resumes monitoring the same `execution_id` |
| k6 hangs | The Supervisor cancels the execution at its deadline and marks it `TIMED_OUT`; it is retried once, then the experiment fails |
| The target crashes during a run | k6 records errors and the safety threshold may abort the run. The evidence is either VALID with a FAIL against the SLO (a real result) or INVALID (aborted). Readiness is checked again before the next execution |
| The load generator is the bottleneck | The evidence is INVALID with `generator_limited`, which is not retryable. The planner replans with that reason, for example with a lower rate or more VUs |
| Vertex AI is unavailable | Bounded retry, then the campaign stops with `FAILURE`, tears down and produces a partial report |
| The token budget runs out mid-campaign | The model callback blocks the call (`blocked_by_budget`); the Stop Evaluator stops with `BUDGET_EXHAUSTED` |
| Postgres restarts | Processes reconnect; uncommitted steps are repeated, which is safe because steps are idempotent |
| The user stops during `PROVISIONING` | The Supervisor tears down the deployment; the campaign is reported as `STOPPED` |
