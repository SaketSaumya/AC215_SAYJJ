# Coordinator and Supervisor

The Coordinator is the deterministic, stateful orchestrator of every campaign. It is the only code that calls agents and harness components, and the only code that changes campaign state. The Supervisor is a separate process that can always stop work, whatever the Coordinator is doing. Rationale: [D5](decisions.md#d5-coordinator-as-a-postgres-backed-state-machine) and [D6](decisions.md#d6-independent-supervisor-and-layered-kill-switch).

Owner: Saumya Saket. Code: `atlas/coordinator/`.

## 1. Campaign state machine

```mermaid
stateDiagram-v2
    [*] --> UNDERSTANDING: POST /campaigns
    UNDERSTANDING --> NEEDS_CLARIFICATION: incomplete
    NEEDS_CLARIFICATION --> UNDERSTANDING: user answers
    UNDERSTANDING --> REJECTED: unsupported
    UNDERSTANDING --> VALIDATING: resolved
    VALIDATING --> NEEDS_CLARIFICATION: fixable errors
    VALIDATING --> REJECTED: target not allowed
    VALIDATING --> AWAITING_APPROVAL: valid
    AWAITING_APPROVAL --> PROVISIONING: user approves, no deployment yet
    AWAITING_APPROVAL --> PLANNING: user approves a limit change
    PROVISIONING --> PLANNING: target ready
    PROVISIONING --> TEARING_DOWN: not ready in time
    PLANNING --> POLICY_CHECK: proposal
    PLANNING --> AWAITING_APPROVAL: limit change requested
    PLANNING --> TEARING_DOWN: planner stops
    POLICY_CHECK --> PLANNING: revise
    POLICY_CHECK --> QUEUED: deferred
    QUEUED --> POLICY_CHECK: retry time reached
    POLICY_CHECK --> EXECUTING: authorized
    POLICY_CHECK --> TEARING_DOWN: rejected or budget spent
    EXECUTING --> PROCESSING: all trials finished
    PROCESSING --> ANALYZING: evidence recorded
    ANALYZING --> PLANNING: continue
    ANALYZING --> TEARING_DOWN: objective met or budget spent
    TEARING_DOWN --> COMPLETED
    TEARING_DOWN --> BUDGET_EXHAUSTED
    TEARING_DOWN --> STOPPED
    TEARING_DOWN --> FAILED
    COMPLETED --> [*]
    BUDGET_EXHAUSTED --> [*]
    STOPPED --> [*]
    FAILED --> [*]
    REJECTED --> [*]
```

Not drawn, to keep the diagram readable:

- A stop request or a deadline moves any active state to `TEARING_DOWN` with outcome `STOPPED`.
- An unrecoverable error in any step moves to `TEARING_DOWN` with outcome `FAILED`.
- `campaigns.outcome` records the final status while teardown runs.

| Kind | States |
|---|---|
| Coordinator works on it | `UNDERSTANDING`, `VALIDATING`, `PROVISIONING`, `PLANNING`, `POLICY_CHECK`, `QUEUED` (after `next_run_at`), `EXECUTING`, `PROCESSING`, `ANALYZING`, `TEARING_DOWN` |
| Waiting for the user | `NEEDS_CLARIFICATION`, `AWAITING_APPROVAL` |
| Final | `COMPLETED`, `BUDGET_EXHAUSTED`, `STOPPED`, `REJECTED`, `FAILED` |

### Trial states

```mermaid
stateDiagram-v2
    [*] --> PENDING: authorized, budget reserved
    PENDING --> LAUNCHING: submit
    LAUNCHING --> RUNNING
    RUNNING --> SUCCEEDED
    RUNNING --> FAILED
    RUNNING --> TIMED_OUT: past deadline_at
    PENDING --> CANCELLED: stop
    LAUNCHING --> CANCELLED: stop
    RUNNING --> CANCELLED: stop
    FAILED --> [*]: a new trial (attempt + 1) if the error is infrastructure and attempts remain
    SUCCEEDED --> [*]
    TIMED_OUT --> [*]
    CANCELLED --> [*]
```

## 2. What each step does

One step = one call of the handler for the campaign's current state, followed by one commit.

| State | Step | Next state |
|---|---|---|
| `UNDERSTANDING` | Build a `CampaignRequest` (intent, `partial_spec`, messages, previous issues) → **Request Understanding Agent**. Save the result as a new spec version (if resolved) or as agent questions (if incomplete) | `VALIDATING` / `NEEDS_CLARIFICATION` / `REJECTED` |
| `VALIDATING` | **Request Validator** with the platform policy and `partial_spec`. Save the validation on the spec version | `AWAITING_APPROVAL` / `NEEDS_CLARIFICATION` (errors become questions) / `REJECTED` |
| `PROVISIONING` | First time: create a `deployments` row and a `ProvisioningSpec` → **Provisioning Worker** `provision`. Later steps: `poll` until `READY`, or until `readiness_timeout_s` is exceeded | `PLANNING` / `TEARING_DOWN` (FAILED) |
| `PLANNING` | Build a `PlanningContext` → **Planning Agent**. Save the proposal and strategy | `POLICY_CHECK` / `AWAITING_APPROVAL` (new spec version with the limit change) / `TEARING_DOWN` (COMPLETED) |
| `POLICY_CHECK` | Load `CampaignState` and `PlatformState` → **Policy Validator** (reserves budget in the same transaction). Save the decision; on authorization create the `experiments` and `trials` rows | `EXECUTING` / `PLANNING` (with feedback) / `QUEUED` (`next_run_at = now + retry_after_s`) / `TEARING_DOWN` |
| `EXECUTING` | For each trial: `PENDING` → check `approved_spec_version` and the stop flag, then **Executor** `submit` (optionally `reset` the target first). `LAUNCHING`/`RUNNING` → `poll`. Retry failed attempts within `max_trial_attempts`. Set `next_run_at = now + 5 s` while any trial is still running | `PROCESSING` when all trials are final |
| `PROCESSING` | For each finished trial → **Result Processor**. Save the evidence. Commit the trial's budget reservations with actual usage | `ANALYZING` |
| `ANALYZING` | Build an `AnalysisContext` → **Analysis Agent**. Save the analysis. Apply the stop rule (below) | `PLANNING` (iteration + 1) / `TEARING_DOWN` |
| `TEARING_DOWN` | Cancel any running trials, **Provisioning Worker** `teardown`, release open reservations, mark the last analysis final | the value in `campaigns.outcome` |

**Stop rule (deterministic).** After each analysis, the campaign ends with:

- `COMPLETED`, if `objective_status == MET`;
- `BUDGET_EXHAUSTED`, if any budget line cannot cover one more minimal experiment.

Otherwise the loop continues. The planner may also end the campaign with `STOP`.

**Renewed approval.** If the planner asks for a limit change, the Coordinator writes a new spec version with the change, runs the Request Validator on it, and waits in `AWAITING_APPROVAL`. The deployment keeps running and approval resumes at `PLANNING`. A rejected change resumes `PLANNING` with the old limits.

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
            if campaign.stop_requested_at:        # checked before every step
                outcome = StepOutcome.to_teardown(STOPPED)
            else:
                handler = HANDLERS[campaign.status]
                async with lease_heartbeat(campaign, worker_id):   # renews the lease during long calls
                    outcome = await handler(campaign)              # calls agents and harness
            commit_step(campaign, outcome)        # outputs + new status + events + row_version check
        except StaleCampaign:
            pass                                  # another process changed it; it will be re-claimed
        except Exception as error:
            record_failure(campaign, error)       # retries with backoff, then TEARING_DOWN (FAILED)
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
| Steps can be repeated safely | Handlers are idempotent: `submit` is keyed on `trial_id`, `provision` on `deployment_id`, `teardown` and `cancel` tolerate repeats, and agent outputs are written only at commit |
| Never blocks on long work | Trials and readiness are polled through `next_run_at`; agent calls are bounded by timeouts shorter than the lease |
| Fair across campaigns | Ordered by `next_run_at`; waiting states are never claimed |
| Scales out | Run more `coordinator` replicas; they share work through the claim query |
| Full audit trail | Each commit appends `campaign_events`; every contract output is stored |

**Failures inside a step.**
- **Transient errors** (Vertex AI 429 or 5xx, Docker API timeout): retry the step up to 3 times with exponential backoff, using `next_run_at`.
- **Agent output that fails Pydantic validation:** one re-ask with the error message, then the step fails.
- **Permanent errors:** the campaign moves to `TEARING_DOWN` with outcome `FAILED` and the error is recorded.

## 4. Supervisor

A single `supervisor` process runs these checks every 2 seconds, each in its own short transaction.

| Check | Action |
|---|---|
| Campaigns with `stop_requested_at` that are still active | Cancel `PENDING`, `LAUNCHING` and `RUNNING` trials through the executor; tear down the deployment; release reservations; set the status to `STOPPED`; append events. This works even while a coordinator holds the lease: the supervisor acts on trials and deployments directly, and the coordinator's commit then fails its `row_version` check |
| Admin kill switch off (`platform_settings.launches_enabled = false`) | Every active campaign gets `stop_requested_at` with reason `kill_switch`. The Policy Validator rejects new launches on its own as well |
| Trials past `deadline_at` | Cancel; mark `TIMED_OUT` |
| Campaigns past `max_campaign_runtime_s` | Stop with reason `deadline` |
| Expired leases | Clear `lease_owner` so another coordinator can claim the campaign |
| Orphans: containers or GKE objects labeled with a campaign that is final or missing | Delete them (`ProvisioningWorker.list_orphans`, executor cleanup) |
| Expired sessions | Mark them revoked |

## 5. Kill switch: layers

| Layer | Trigger | Effect | Works if… |
|---|---|---|---|
| 1. User stop | `POST /campaigns/{id}/stop` | The API writes `stop_requested_at` and an event; it returns immediately | the API and DB are up |
| 2. Coordinator check | Before every step and every launch | No new trial is launched after a stop | a coordinator is running |
| 3. Supervisor | Every 2 seconds | Cancels running trials, tears down, releases budget | the supervisor is running, even if coordinators are stuck or down |
| 4. Admin kill switch | `PUT /admin/kill-switch` | Policy Validator denies all launches; Supervisor stops all campaigns | the supervisor is running |
| 5. Self-limiting load | Built into each trial | k6 runs for a fixed duration with abort thresholds; containers have a stop timeout; GKE Jobs have `activeDeadlineSeconds` | always, even if every ATLAS process is down |

## 6. Failure scenarios

| Scenario | What happens |
|---|---|
| A coordinator crashes in the middle of `EXECUTING` | k6 keeps running within its own limits. The lease expires after 60 s, and another coordinator resumes polling the same handle |
| k6 hangs | The Supervisor cancels the trial at `deadline_at` and marks it `TIMED_OUT`; the Result Processor marks its evidence `failed` |
| The target crashes during a trial | k6 records errors and the thresholds may abort the run; the evidence shows the error rate; the Analysis Agent may report it as a finding. Readiness is checked again before the next trial |
| Vertex AI is unavailable | The step retries with backoff, then the campaign fails cleanly with teardown |
| The token budget runs out mid-campaign | The model callback blocks the call (`blocked_by_budget`); the Coordinator ends the campaign as `BUDGET_EXHAUSTED` |
| Postgres restarts | Processes reconnect; uncommitted steps are repeated, which is safe because steps are idempotent |
| The user stops during `PROVISIONING` | The Supervisor tears down the deployment; the status becomes `STOPPED` |
