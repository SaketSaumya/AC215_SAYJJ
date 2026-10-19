# Policy Validator

**Owner:** Yuanke.

Implement this deterministic harness component here. Use `atlas_contracts` for network payloads and the shared persistence/storage packages where needed. The coordinator invokes operations through the harness internal API. Persist operation state with stable identifiers for retries.

There is deliberately no separate manifest-validation component in this scaffold. Its ownership and approved deployment contract remain open issues #3 and #12; do not assume they have been assigned to this component.

## Local rules implemented

`basic.py` keeps the existing Coordinator/harness dictionary interface and local JSON authorization records. `check_experiment_rules()` is a side-effect-free helper for campaign-limit and budget checks; the surrounding validator handles decisions and the existing local run-slot check.

- Require a nonempty experiment ID and a positive integer attempt number.
- Validate the experiment, campaign, and all remaining-budget fields using existing shared models. Missing budget information must not bypass admission checks; malformed or non-finite budget values are rejected.
- Check offered RPS, warm-up plus measurement duration, remaining experiment count/runtime/cost, and remaining budgets against the campaign's approved totals. Cost uses the existing shared `COST_PER_SECOND_USD` estimate.
- Preserve the user's fixed `target_rps` for performance characterization. Capacity estimation can still propose other rates within the campaign limits.
- Return all collected rule violations before checking temporary slot contention. Rule violations are `REJECTED`; an otherwise admissible experiment is `DEFERRED` while the local generator is busy.
- Preserve existing idempotent decisions and re-evaluate deferred requests when capacity becomes available. New approvals use policy version `local-basic-2`; existing stored decisions are not migrated.

The pre-existing coarse VU guard is retained for compatibility. It is not a formal mapping from VUs to HTTP concurrency, nor a platform-wide admission guarantee.

## Verification

From `src/harness-service`:

```bash
uv run pytest tests/unit/test_basic_policy.py tests/unit/test_harness_api.py -v
```

Tests cover exact limit boundaries, warm-up budget consumption, insufficient/missing/malformed budgets, inflated remaining budgets, characterization rate preservation, invalid decision identifiers, idempotency, and deferral followed by approval when the slot becomes free. These tests do not require Docker.
