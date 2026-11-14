# GCS experiment artifacts

The experiment artifact bucket is `gs://atlas-513600-artifacts` in `us-east1`, project `atlas-513600` (number `137413154615`). It uses Standard storage, uniform bucket-level access, and enforced public access prevention. It is separate from the existing Cloud Build bucket.

PostgreSQL stores campaign state; MongoDB stores experiment evidence and feedback. This bucket stores raw files such as k6 metrics. The Kubernetes Executor in `src/harness-service/atlas_harness/executor/k6/k8s_runtime.py` uploads run artifacts and downloads them into the Harness artifact directory for the Result Processor, which fetches the raw metrics from the bucket itself when that local copy is missing ([metrics storage and result processing](../../../docs/ms3/metrics-and-results.md)). This bundle supplies its bucket/identity setup and a standalone access check.

## Reproduce the bucket and identity setup

Run these commands only when creating this setup for the first time. If the bucket exists, inspect its configuration rather than recreating it:

```bash
gcloud storage buckets create gs://atlas-513600-artifacts \
  --project=atlas-513600 --location=us-east1 \
  --default-storage-class=STANDARD \
  --uniform-bucket-level-access --public-access-prevention
kubectl apply -f infra/kubernetes/artifacts/service-account.yaml
```

Grant the Kubernetes ServiceAccount access directly through Workload Identity Federation for GKE. No service-account key file is required:

```bash
atlas_artifact_identity="principal://iam.googleapis.com/projects/137413154615/locations/global/workloadIdentityPools/atlas-513600.svc.id.goog/subject/ns/atlas/sa/atlas-artifacts"
gcloud storage buckets add-iam-policy-binding gs://atlas-513600-artifacts \
  --member="$atlas_artifact_identity" --role=roles/storage.objectCreator --condition=None
gcloud storage buckets add-iam-policy-binding gs://atlas-513600-artifacts \
  --member="$atlas_artifact_identity" --role=roles/storage.objectViewer --condition=None
```

These bindings grant creation, reading and listing on this bucket. They do not grant object deletion or overwrite. The Kubernetes Executor uses unique run paths with generation preconditions: `gs://atlas-513600-artifacts/campaigns/<safe-campaign-id>/runs/<safe-run-id>/<token>/<artifact-name>`. It uploads `summary.json`, `metrics.json.gz`, and available stdout/stderr before the final `exit_code` object. The completion marker is checked before accepting uploaded results. `<token>` separates individual execution attempts; ID segments are sanitized by the runtime.

## Verify from a Pod

The isolated smoke Job uses `atlas-artifacts`, not the user's Cloud Shell login. It has no database Secrets and does not change the existing Harness Deployment:

```bash
kubectl apply -f infra/kubernetes/artifacts/smoke-job.yaml
kubectl wait --for=condition=complete job/atlas-gcs-smoke -n atlas --timeout=15m
kubectl logs job/atlas-gcs-smoke -n atlas
```

Expected logs include two PASS messages: creation of a new object, then downloading and comparing its content. Each Pod uses a distinct `smoke/<pod-name>/check.txt` path. The test object remains as evidence; the Job is eligible for automatic cleanup after one day. The CLI image uses the upstream `stable` tag for this setup check; record its actual image digest when saving reproducibility evidence.

If the Job fails, read its logs and Pod events. IAM changes can take time to propagate; do not respond to a first permission error by granting broad project permissions. After resolving the issue, delete only the previous `atlas-gcs-smoke` Job and recreate it to rerun. Deleting the Job does not delete the GCS object.

## Application handoff

The Kubernetes Executor defaults its Job Pods to `serviceAccountName: atlas-artifacts`; its uploader uses the Cloud CLI and workload credentials. The Harness downloads artifacts using the GCS JSON API with a metadata-server token, so its Pod also needs bucket read access. Run the Harness as `atlas-artifacts`, or explicitly grant its chosen identity equivalent read access. This bundle does not modify existing application Deployments.

Kubernetes permissions to manage Jobs/Deployments and GCS object permissions are separate. Apply the namespace-scoped [executor RBAC](../harness/executor-rbac.yaml) and [target provisioning RBAC](../provisioning/target-rbac.yaml) for the Harness identity. Mount persistent storage at `ATLAS_RUNTIME_DIR` and keep one Harness replica for its single-owner registry. Select `ATLAS_EXECUTOR_BACKEND=kubernetes` and the bucket/project configuration described in the [runtime guide](../../../src/harness-service/atlas_harness/executor/k6/README.md). The runtime retains `gcs.json` object references and passes downloaded local paths to the Result Processor; the Processor does not need to interpret `gs://` paths.

## Verified deployment

Cloud Shell verification on 2026-11-09 confirmed bucket creation, both IAM bindings, and a completed `atlas-gcs-smoke` Job. Pod `atlas-gcs-smoke-8vf4k` uploaded and downloaded `gs://atlas-513600-artifacts/smoke/atlas-gcs-smoke-8vf4k/check.txt`; byte comparison passed. This verifies workload-identity upload/read access. A real campaign on the integrated Kubernetes backend is a separate verification of k6 execution, artifact upload/download, evidence processing and cleanup; the standalone access check does not establish that complete flow.
