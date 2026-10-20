# Policy Validator

**Owner:** Yuanke.

Before k6 sends any traffic, this component checks whether the proposed experiment fits the approved campaign and its remaining budget. It returns an approval, a rejection with reasons, or a request to wait while the local load generator is busy.

The Coordinator calls `POST /internal/v1/policy/decisions`. This is deterministic Python code; it does not call a model.

## What it checks

- The experiment ID is nonempty and the attempt is a positive integer.
- Experiment, campaign, and remaining-budget values match the shared models. Missing, malformed, or non-finite budget values are rejected.
- Offered RPS and total duration stay within the approved limits. Warm-up counts toward both runtime and estimated cost.
- Enough experiment slots, runtime, and estimated cost remain. Remaining budget cannot exceed the original approved totals.
- Performance characterization keeps the user's fixed `target_rps`; capacity estimation can try other rates within the limits.

Cost uses the shared `COST_PER_SECOND_USD` estimate, not a live cloud bill. The existing VU check is a coarse guard rather than an exact HTTP concurrency limit.

## Decisions and execution

The input contains `experiment_id`, `attempt`, `experiment_spec`, `campaign_spec`, and `campaign_state.remaining_budget`. The Coordinator supplies the budget; the validator checks it without deducting it.

- `APPROVED` includes an authorized plan with a `run_id`, experiment specification, and authorization metadata.
- `REJECTED` includes the reasons and violated rules. Invalid proposals are rejected even when the generator is busy.
- `DEFERRED` means the proposal passed the checks but the generator is busy. The Coordinator can retry later.

`basic.py` stores decisions and authorized plans as local JSON under the harness runtime directory. Repeating the same experiment ID and attempt returns the stored decision; deferred requests are checked again. The Executor verifies the run ID and exact experiment against the stored plan before starting k6.

`check_experiment_rules()` contains the campaign and budget checks without changing state. `BasicPolicyValidator` handles stored decisions and the local active-run check. That check does not atomically reserve resources or provide authorization expiry.

Deployment configuration is checked separately by the Provisioning Worker's `authorize()` method. Policy approves the experiment workload; the worker validates the proposed deployment.

## Checks you can run

From `src/harness-service`:

```bash
uv sync
uv run pytest tests/unit/test_basic_policy.py tests/unit/test_harness_api.py -v
```

These tests need no Docker. They cover approval and restart persistence, exact limits, warm-up costs, missing or invalid budgets, fixed-rate characterization, rejected proposals, and deferral followed by approval when the generator becomes free.
