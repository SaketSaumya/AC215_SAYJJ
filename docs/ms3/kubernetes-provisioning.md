# Kubernetes target provisioning (Akul)

## Scope and flow

Coordinator selects `ProvisioningContext.backend` (`compose` by default, `kubernetes` on GKE), namespace, image, port and service resources. Planning and provisioning remain parallel: planning chooses the load experiment; provisioning uses the campaign's current service resources, not the proposed request rate.

```mermaid
flowchart TD
  C[Coordinator: approved campaign and service resources] --> P[Planning agent and policy validation]
  C --> A[Provisioning agent: generate Deployment and Service YAML]
  A --> C2[Coordinator: persist proposal]
  C2 --> V[Provisioning worker: independent manifest validation]
  V --> C3[Coordinator: persist authorized bundle]
  C3 --> W[Provisioning worker: create target resources]
  W --> R[READY: internal Service URL and resource UIDs]
  P --> J[Coordinator joins authorized experiment and READY target]
  R --> J
  J --> E[Remi's Kubernetes k6 Executor]
  E --> RP[Result Processor and analysis]
  RP --> CL[Coordinator requests target cleanup]
```

The agent returns `ProvisioningResult` with `backend=kubernetes`, `kubernetes_yaml`, and `service_name`. It has no cluster access. Template mode renders deterministic configuration; Gemini mode returns the approved structure and is checked against exactly the same allowlist. A model failure is not silently replaced with template output.

The worker validates the original coordinator context, namespace, CPU/memory caps, identities, all manifest fields and bundle hash. It accepts exactly one Deployment and one ClusterIP Service inside a Kubernetes List. It creates no public load balancer, extra replicas, storage, secrets, environment variables, or command overrides. Target Pods do not mount a Kubernetes API token.

READY includes `backend`, `namespace`, `deployment_uid`, `service_uid` and an endpoint such as `http://target-<digest>.atlas-targets.svc.cluster.local:80`. Kubernetes results have no laptop endpoint or Docker container IDs. The harness checks the live deployment and HTTP reachability before returning READY. Remi's executor accepts this Service DNS name; it sends its results to the Result Processor, not to the provisioning worker.

## Recovery and ownership

One harness replica is supported. Async locks serialize each deployment's create/cleanup requests within that process. A deterministic name derived from campaign/deployment IDs makes duplicate calls recoverable.

Before creating workloads, the worker writes a namespaced ConfigMap containing only identity, manifest hash, port/health path, creation time and approved resource manifests. Campaign workload headers and request bodies are excluded. Status is reconstructed from Kubernetes rather than local files, so harness Pod replacement does not lose target records.

Changed or foreign resources are rejected rather than adopted. Kubernetes default fields are permitted, but explicitly approved fields must match. Equivalent resource units (e.g. `500m` and `0.5`) are accepted. Changed CPU/memory requests are rejected. GKE Autopilot can adjust requested resources: choose a supported configuration before launch; the worker must not silently claim the original allocation was tested. See [GKE resource admission](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/autopilot-resource-requests).

Cleanup first creates a retirement marker, even when no deployment record exists, checks ownership, and deletes only the named Deployment and Service using UID preconditions. Deploy checks retirement under the same lock before writing its first record, so cleanup that wins the lock cannot be undone by a delayed request or retry. Foreground deletion is polled before reporting DELETED. A retained tombstone prevents an old deployment request from recreating a retired target. Failed cleanup is retryable. Orphan cleanup requires the coordinator's authoritative active campaign list and a minimum age of five minutes. A single ConfigMap list snapshot identifies already-deleted records without per-record GETs or repeated cleanup. Cleanup rechecks the terminal marker under the deployment lock so concurrent requests do not double-count completion. Each sweep processes at most four eligible targets concurrently, rotating through eligible names to prevent persistent failures from starving later targets. A 15-second list timeout plus 60 seconds per concurrent cleanup keeps API waits below the coordinator's 90-second RPC timeout. Deferred records are counted as skipped; only newly completed retirements are counted as deleted. The rotation cursor is process-local; durable markers still survive harness restarts. Overlapping sweeps do not queue another batch.

Lifecycle ConfigMaps/tombstones are deliberately retained. An operator retention policy for old records is a future task. This does not provide distributed locking for multiple harness replicas.

## Configuration and rollout handoff

Local Compose defaults are unchanged. For GKE:

| Service | Configuration |
|---|---|
| Coordinator | `ATLAS_PROVISIONING_BACKEND=kubernetes`, `ATLAS_TARGET_NAMESPACE=atlas-targets`, `ATLAS_STUB_SERVICES=` |
| Agents | Existing `ATLAS_PROVISIONING=gemini` or explicit `template`; backend comes from context |
| Harness | `ATLAS_PROVISIONING_BACKEND=kubernetes`, `ATLAS_TARGET_NAMESPACE=atlas-targets`, `ATLAS_EXECUTOR_BACKEND=kubernetes`, `ATLAS_TARGET_READINESS_TIMEOUT_SECONDS=180` |

Apply `infra/kubernetes/provisioning/target-rbac.yaml` only after platform-owner review. It creates the dedicated target namespace and grants the harness identity create/get/delete on its Deployments and Services, create/get/list on lifecycle ConfigMaps, and read access to target Pods for diagnostics. No Secret or cluster-wide permissions are granted. The binding uses `atlas/atlas-artifacts`, matching Remi's executor setup; target Pods use a different, unprivileged identity.

The shared harness deployment must actually use the selected ServiceAccount. The executor also needs its separate executor RBAC, GCS access, and persistent `ATLAS_RUNTIME_DIR` volume. Its Job lifecycle registry remains file-based. These are platform/storage rollout prerequisites, not changes applied automatically by the provisioning worker. Lareina owns deploying updated service images; Yuanke owns storage and identities. Coordinate namespace networking so harness/k6 can reach target Services and resolve DNS.

Deploy updated contracts with coordinator, agents, and harness together. Use immutable application image digests for recorded MS3 evidence. Do not use a local Docker-only image name in GKE.

## Supported targets and limitations

- Registry-accessible Docker image, explicit container port, one replica, optional HTTP health path.
- Without a health path, the Pod uses a TCP readiness probe and the harness checks HTTP reachability (an authentication error still proves reachability, not workload correctness).
- Uploaded tar files still work in local Compose mode. GKE rejects them with an instruction to publish the image to Artifact Registry first. A tar-to-registry publication pipeline is outside this change.
- No live GKE workload, RBAC, shared deployment, or Gemini call was executed as part of unit verification.
- Code review and fake-API tests do not prove cluster admission, networking or image compatibility. A real smoke/restart/cleanup run remains required before MS3 evidence is complete.

## Verification commands

From the repository root with project dependencies installed:

```sh
export PYTHONPATH=shared/contracts:shared/persistence:src/harness-service:src/agents-service:src/coordinator-service
python -m pytest -c /dev/null -o asyncio_mode=auto --rootdir=. --confcutdir=. \
  tests/contracts src/harness-service/tests/unit src/coordinator-service/tests/unit \
  src/coordinator-service/tests/integration/test_campaign_flow.py \
  src/coordinator-service/tests/integration/test_failure_paths.py -q
```

The tests cover generation and independent validation, API handoff, worker restart, duplicate deploy, partial resources, readiness timeout, unreachable Service, API permission failure, changed live resources, foreign-resource deletion refusal, UID preconditions, retirement, orphan inventory, and exclusion of workload credentials from lifecycle records. Coordinator memory-store flow and failure tests are included; database variants skip unless test database URLs are set.

For real GKE evidence, record the code SHA and image digests first; capture the running target Deployment/Pod/Service, its ready endpoint, a small k6 run and raw artifacts, harness restart recovery, and confirmed cleanup. Do not claim a live test from a dirty working tree or mocked results.

Local verification on 2026-11-12: **410 passed, 23 skipped**, with one existing Starlette/httpx deprecation warning. The skipped cases require explicitly configured PostgreSQL/MongoDB test databases. These are local automated results, not cloud execution evidence.

Provisioning-only PR verification: after applying the implementation to main `207ca26` without unrelated MS2 UI/evidence commits, the same command passed **405 tests, with 22 database-dependent skips**. This is the PR branch's validation result.

PR #10 review follow-up: regression tests cover unknown cleanup winning the lock before deploy, restart after retirement, interrupted marker creation, repeated sweeps with no per-record GETs for retired targets, concurrent cleanup without duplicate counts, and fair progress past a stuck deletion. Retained ConfigMaps are still included in the single list snapshot; long-term record retention/pagination remains an operational scalability consideration.

Review-fix verification (2026-11-13): **410 passed, 22 database-dependent skips**, including 25 Kubernetes provisioning tests. One existing Starlette/httpx deprecation warning remains. No live GKE resources were changed during this verification.
