# Executor

**Owner:** Lareina (Jiayu).

Implement this deterministic harness component here. Use `atlas_contracts` for network payloads and the shared persistence/storage packages where needed. The coordinator invokes operations through the harness internal API. Persist operation state with stable identifiers for retries.

There is deliberately no separate manifest-validation component in this scaffold. Its ownership and approved deployment contract remain open issues #3 and #12; do not assume they have been assigned to this component.

## Local ExperimentExecutor

`executor.py` now wraps the k6 runtime with a persistent single-host lifecycle:

| Method | Behavior |
|---|---|
| `await submit(request, idempotency_key)` | Persists SUBMITTED and schedules background work; returns `ExecutionHandle` |
| `get_status(run_id)` | Reads the latest runtime/registry status |
| `get_record(run_id)` | Returns the complete record, including partial artifacts and failure reason |
| `get_result(run_id)` | Returns raw results for terminal runs; raises `ExecutionNotFinished` while active |
| `await wait(run_id)` | Waits without polling; cancelling the waiter does not cancel the workload |
| `await cancel(run_id, reason)` | Persists the first cancellation request, cancels once, and awaits runtime cleanup |
| `await close()` | Cancels managed work, reconciles pending cleanup, then releases ownership |

Usage (inside a long-lived async application):

```python
from atlas_harness.executor.executor import ExperimentExecutor

# Implement this using trusted policy/reservation state and worker deployment state.
# Raise on denial, expired authorization or a mismatched/stale deployment.
# Return None on success; do not allocate a new reservation on every check.
async def verify_execution(request):
    await policy_client.verify_existing_authorization(request)
    await deployment_client.verify_ready_target(request)

async with ExperimentExecutor(verify_execution=verify_execution) as executor:
    handle = await executor.submit(execution_input, idempotency_key="round-1-attempt-1")
    record = await executor.wait(handle.run_id)
```

The policy/deployment clients above illustrate the required integration; they
are not supplied by this package. There is no allow-all verifier default, and
`ExecutionInput` remains data rather than proof of permission. Checks run at
admission and again immediately before runtime launch, each with a timeout.
`scripts/demo_execution.py` first invokes real Gemini planning, then uses its own
exact-request verifier and live inspection for the accepted proposal and fresh
nginx target, without claiming production authorization. STOP, FAILED and
over-limit proposals never proceed to deployment.

Idempotency keys are scoped to a campaign. An identical key/request returns the
same handle, including after restart, without new load. Changed payloads or reuse
of a run ID with another key are rejected. Distinct attempts need distinct run IDs
and keys. The service must keep the event loop alive; submit alone is not a daemon.

The default state directory is `runtime-artifacts/executor/`, with registry files
and k6 run artifacts. A host filesystem lock permits only one active Executor
owner. All processes sharing a runtime/artifact store must use the same registry
directory. This implementation is not a distributed queue and must not be scaled
to multiple owners by selecting different registry directories.

Startup reconciles interrupted runs and pending generator cleanup under that
lock. It does not rerun experiments: interrupted load is cleaned up and recorded
as FAILED/PROCESS_RESTART; completed results remain readable. Failed cleanup is
not labelled successful recovery. Startup fails, or shutdown retains ownership,
until reconciliation can succeed (for example after Docker becomes reachable).
Recovery manages only uniquely labelled generator containers from stored
operation metadata. The Coordinator remains responsible for target cleanup;
independent deadline supervision and distributed reservation admission remain
integration work. Abrupt termination can leave load running until recovery occurs.

Cancellation reasons/timestamps persist in registry metadata. A cancellation that
loses a race with completion can return SUCCEEDED. Cleanup failure returns FAILED;
the receipt never claims cancellation succeeded merely because it was requested.
Reads here are internal operations; public API ownership/authentication remains
the coordinator's responsibility.

Verification:

```bash
python -m pytest src/harness-service/tests/unit/test_executor.py -q
python scripts/demo_execution.py  # real Gemini + local Docker demo; requires GEMINI_API_KEY
```
