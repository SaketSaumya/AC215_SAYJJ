# k6 assets

Owner: Lareina. Version k6 workload templates here; generated scripts are runtime artifacts, not checked-in credentials or outputs.

## Local runtime

`runtime.py` implements `await K6Runtime(settings).run(execution_input)` as an
internal single-run primitive. It returns a terminal `ExecutionRecord` with
`RawExecutionResults`, writes `record.json`, and retains the script, available
summary/raw metrics, and k6 stdout/stderr under `runtime-artifacts/execution/`.
The directory is derived from the campaign/experiment/run IDs; existing runs are
rejected before Docker changes. Idempotent submission and status/cancel APIs now
live in the parent `ExperimentExecutor`, which also invokes `read_record`,
`needs_recovery` and `recover` under its host-owner lock. `started_at` records successful
return from `docker start`, not the first measured request.

Before calling, the trusted Executor must authorize the exact workload, remaining
budget, generator resources and deadline, and verify the target against the
provisioning worker's stored deployment. `ExecutionInput` is not authorization.
The runtime adds basic campaign rate/time and endpoint consistency checks only.
It does not equate VUs with concurrent HTTP requests or implement global admission.

Docker Engine, a pre-existing `atlas-local` network, a READY target on that network,
and the configured k6 image are required. The default is `grafana/k6:1.0.0`, matching
the inspect test. Pre-pull it explicitly; runtime creation uses `--pull never`.
The CLI runs on the Docker host and bind-mounts its local artifact directory;
remote Docker daemons are unsupported. The container runs with the host UID/GID,
fixed configurable generator CPU/memory limits, dropped capabilities and no-new-privileges.
Operator settings, not model output, select the image and generator limits.

The overall deadline covers create/start/wait and equals scheduled load duration
plus `overhead_seconds` (default 30). Cleanup commands have separate bounded
timeouts. An unavailable Docker Engine can prevent cleanup; the returned failure
and retained record require reconciliation. Process crashes and repeated task
cancellation still require the future Executor/Supervisor recovery mechanism.
Task cancellation records `CANCELLED`, attempts cleanup, then propagates
`CancelledError`; cleanup failure instead records `FAILED`. Only this invocation's
uniquely named and labelled generator container is removed. The target deployment
is never deleted by this runtime. `operation.json` records the uniquely owned
generator and cleanup completion. Recovery uses it to reconcile interrupted work
without relaunching load; automatic recovery requires the parent Executor.

`docker wait` returns the container's exit code in stdout; CLI success alone is
not workload success. Exit zero requires summary and raw-metric files to exist,
but is not proof of valid measurements or SLO success. The exported summary
includes warm-up. Result processing must select `phase=measurement` HTTP samples
from raw metrics and inspect achieved load, dropped/interrupted iterations and
generator limitations. Raw metrics do not yet have a disk quota. Artifact folders
can contain request credentials in generated scripts; do not publish them.

Unit verification (no Docker or Gemini calls):

```bash
python -m pytest src/harness-service/tests/unit/test_k6_runtime.py -q
```

## Local planning-to-execution demo

Start Docker Desktop, set `GEMINI_API_KEY` in the same shell (do not commit it),
and explicitly cache both images:

```bash
docker pull nginx:alpine
docker pull grafana/k6:1.0.0
python scripts/demo_execution.py
```

This script validates a fixed campaign and calls the real Planning Agent with
Gemini, including its critic/reviser loop. It persists the planning result under
`planning/<campaign_id>/result.json` and prints it. STOP ends the demo without
deployment; FAILED or a proposal outside demo limits returns failure without
deployment. Model errors never fall back to a hand-written experiment.

For an accepted proposal, `TemplateGenerator` proposes Compose without a model,
the worker deploys nginx, and the demo verifies its recorded/live ownership. The
exact model-generated `ExperimentSpec` is passed to the Executor; it is not
clamped or rewritten. The rate remains the user's 5 RPS, with at most 10 seconds
including warm-up and an independent maximum of 2 generator VUs. The campaign
notes suggest 1 second warm-up and 5 seconds measurement, but the model chooses
the actual durations within these bounds. The VU cap is a local demo rule, not
an inferred mapping from max_concurrency. HTTP sample counts can therefore vary.
The runtime cleans up its generator; a `finally` block requests target cleanup.
The demo checks that raw metrics include measurement HTTP 200 samples. This is
a connectivity/artifact smoke check, not an SLO or statistical-validity decision.
This scoped, sequential local demo does not implement production policy admission
or the Coordinator's eventual parallel planning/provisioning workflow.
Results and provisioning records remain under `runtime-artifacts/execution-demo/`;
override with `--state-dir`. Shared network and cached images remain available.

## Kubernetes runtime (GKE)

`k8s_runtime.py` implements the same four-method contract as `K6Runtime`
(`run`, `read_record`, `needs_recovery`, `recover`), so `ExperimentExecutor`
is unchanged. Select it with `ATLAS_EXECUTOR_BACKEND=kubernetes`; the default
remains the local Docker runtime.

| Step | Docker runtime | Kubernetes runtime |
|---|---|---|
| Script | `script.js` in the bind-mounted run folder | ConfigMap `atlas-k6-<token>` |
| Generator | `docker create/start` | Job `atlas-k6-<token>`: `backoffLimit: 0`, `activeDeadlineSeconds` = load duration + `k8s_overhead_seconds`, requests = limits |
| Wait | `docker wait` | Poll the Job's `Complete`/`Failed` condition |
| Results | Written to the run folder | k6 (init container) writes to an `emptyDir`; the `upload` container gzips the raw metrics and copies them to `gs://<bucket>/campaigns/<campaign>/runs/<run>/<token>/` with `--if-generation-match=0`, uploading `exit_code` last as the completion signal |
| Hand-off | Local paths | The harness downloads the files back into the run folder, so `result.artifacts` stay local paths; `result.remote_artifacts` (and `gcs.json`) list the durable GCS copies, which the Result Processor fetches when the local file is gone |
| Cancel / cleanup | `docker kill/rm` | Delete the Job (Background propagation) and ConfigMap; `ttlSecondsAfterFinished` is a backstop |

Status mapping follows `docs/design/execution.md` §3: exit 0 → `SUCCEEDED`;
exit 99 (threshold abort) → `SUCCEEDED` with `aborted_by=THRESHOLD`; other
exit codes → `FAILED`; Job `DeadlineExceeded` → `TIMED_OUT`; no completed
upload → `FAILED` with the Pod's waiting/terminated reason (for example
`ErrImagePull`). Recovery never relaunches load.

The endpoint check accepts in-cluster DNS names (`svc`, `svc.<ns>`,
`svc.<ns>.svc.cluster.local`) for the deployment's `service_name`.

Cluster prerequisites (coordinate with the platform/storage owners):

1. The harness Pod's ServiceAccount has the Role in
   `infra/kubernetes/harness/executor-rbac.yaml` (Jobs, ConfigMaps, Pods in `atlas`).
2. The harness identity can read the artifact bucket (running the harness as
   `atlas-artifacts` gives this through Workload Identity).
3. Job Pods run as `atlas-artifacts` (create/read, no overwrite or delete).
4. The Executor registry (`ATLAS_RUNTIME_DIR`) must survive harness restarts:
   mount a PersistentVolumeClaim there. It is still a single-owner registry, so
   run one harness replica.

Both clients use `httpx` only (in-cluster Kubernetes REST API and the GCS JSON
API with a metadata-server token), so no new dependencies or lock changes.
Scripts are stored in a ConfigMap: do not put request credentials in workloads
until a Secret-based path is added.

```bash
python -m pytest src/harness-service/tests/unit/test_k8s_runtime.py -q
```
