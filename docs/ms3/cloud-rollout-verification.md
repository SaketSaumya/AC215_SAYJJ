# Cloud rollout and integration verification — 2026-11-13 (America/New_York)

## Version and scope

Vertex PR #11 merged at user request. Application source is clean merged main
`dee84b8` (full SHA available from Git); PR #10 provisioning and PR #12 database/GCS
setup are included. Images were built from `git archive HEAD src shared .dockerignore`,
not the local working tree. Cloud Build `2e5f0980-1d12-4d79-b9f4-902d57396066`
succeeded. All four deployments use the digests in [cloud-images.json](evidence/cloud-images.json).
Deployment patches and evidence are committed separately from application source.

The first build (`601eae36-18d3-4ac1-946b-eed88a52666a`) failed because frontend
requires a subdirectory build context. Corrected in the saved build configuration;
no application-source changes were needed. Tests initially required separate
agent/backend invocations (duplicate test module names) and permission to bind
localhost sockets; final results are below.

## Applied configuration

- Vertex Gemini `gemini-3.5-flash-lite`, global endpoint, project `atlas-513600`.
  All four agents explicitly use Gemini; Agents run as `atlas-agents-vertex`.
- Kubernetes provisioning in `atlas-targets` with namespace-scoped RBAC.
- Harness Kubernetes k6 executor, identity `atlas-artifacts`, artifact bucket
  `atlas-513600-artifacts`. Existing bucket IAM was reused.
- Harness has one replica, Recreate strategy and a new 10 GiB RWO runtime PVC.
- Coordinator target defaults: 0.5 CPU / 1024 MiB. k6 memory: 1024 MiB.
- Existing database credentials/references and databases retained. No database
  reinitialization or credential export. Coordinator reports no stubbed services.
- Frontend remains internal, accessible through kubectl port-forward on port 3002.

See [reusable rollout configuration](../../infra/kubernetes/application/README.md).

## Local verification

- Backend/contracts/coordinator flow and failure tests: **410 passed, 22 skipped**.
  Skips require configured test databases, not the production cloud database.
- Agents unit tests: **135 passed**.
- One existing Starlette/httpx deprecation warning.

## Live provisioning, recovery and cleanup

An isolated direct Harness smoke test used a deterministic proposal to test the
worker separately from model generation. QuickPizza was pinned to
`ghcr.io/grafana/quickpizza-local@sha256:29dbf276f9d7f82a20c250f8bfcf6e482491118c8a8a6db7cc6fe163e59a9b79`.
Campaign identity `cloud-recovery-dee84b8`, deployment `provision-1`.

The worker authorized and deployed it, reported READY, and returned the same
Deployment UID `5baf19bf-c0fb-44c8-8384-930f792aa360` and Service UID
`744b4eb4-df1d-48c1-a93e-9c89b356421d` after Harness restart. Cleanup returned
DELETED; retrying the original authorized bundle returned FAILED with retirement
reason, without recreating workloads. [Recovery result](evidence/provisioning-after-restart.json),
[cleanup and delayed retry](evidence/provisioning-cleanup.txt).

## Live end-to-end campaign

Campaign: `a3bdc1ca-7d52-4bde-831f-5709f4ec72be`.

Requests went through the deployed frontend's nginx proxy via port-forward,
not directly to local services. [Submitted request](evidence/cloud-request.json)
contained the pinned target and natural-language intent. Vertex Request Understanding
resolved one campaign. We inspected its hard bounds before approval: 10 RPS,
5 maximum VUs, one experiment, maximum duration 20 seconds, total budget $1.

Vertex planning proposed 10 seconds measurement + 5 seconds warmup. Vertex
provisioning generated manifests; worker validation and deployment passed. k6 ran
as a Kubernetes Job and uploaded summary, compressed metrics, stdout, stderr and
exit-code marker to GCS. Harness downloaded artifacts; Result Processor produced
VALID evidence; Vertex analysis generated findings; Coordinator persisted report
and finished with OBJECTIVE_REACHED. Automatic target cleanup completed.

| Measurement | Result |
| --- | --- |
| Requested / achieved rate | 10 / 10 requests per second |
| Measurement requests | 100, all HTTP 200 |
| p95 latency | 0.9701 ms |
| Error rate | 0% |
| Evidence quality | VALID |
| Campaign status | FINISHED |

[Events](evidence/cloud-events.json), [history](evidence/cloud-history.json),
[report](evidence/cloud-report.json), [GCS artifact paths](evidence/gcs-artifacts.txt),
[actual k6/uploader image IDs](evidence/k6-container-status.json).
The generator and uploader used configured tags; their resolved digests are captured.
This single small characterization test is not a capacity benchmark.

After completion, Coordinator was restarted. The frontend still served React;
the same FINISHED campaign, report and VALID history remained accessible.
[Persistence verification](evidence/restart-verification.json).
No target Deployments, Pods or Services remained in `atlas-targets` afterward;
lifecycle ConfigMaps are deliberately retained. [Cleanup inventory](evidence/targets-after-cleanup.txt).

## Browser use and remaining limits

```sh
kubectl --context gke_atlas-513600_us-east1_atlas-dev-cluster \
  -n atlas port-forward service/frontend 3002:3000
```

Open `http://localhost:3002/#/campaigns/a3bdc1ca-7d52-4bde-831f-5709f4ec72be`.
No public ingress was created. The run was tested through the frontend HTTP proxy;
interactive browser clicks and screenshot capture were not performed in this run.
Use a registry image and explicit port; uploaded tar targets remain local-only.
Full capacity-search behavior, larger loads, concurrent campaigns and active-run
crash recovery were not verified here. k6 scripts currently use ConfigMaps: use
public demo requests, not private authorization tokens, until Secret support lands.
