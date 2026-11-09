# GCS experiment artifacts

The experiment artifact bucket is `gs://atlas-513600-artifacts` in `us-east1`, project `atlas-513600` (number `137413154615`). It uses Standard storage, uniform bucket-level access, and enforced public access prevention. It is separate from the existing Cloud Build bucket.

PostgreSQL stores campaign state; MongoDB stores experiment evidence and feedback. This bucket stores raw files such as k6 metrics. Creating the bucket and granting access does not yet implement the application upload/download adapters.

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

These bindings grant creation, reading and listing on this bucket. They do not grant object deletion or overwrite. Application uploads should use unique run/attempt paths and generation preconditions rather than overwriting objects. Suggested handoff format for the execution/processing owners: `gs://atlas-513600-artifacts/campaigns/<campaign_id>/runs/<run_id>/<artifact-name>`. Agree on the exact completion signal and retry semantics before wiring the adapters.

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

An execution or processing Pod can use `serviceAccountName: atlas-artifacts` with the Google client library's default credentials. This setup has not changed any existing workload's ServiceAccount. Coordinate with the workload owner before doing so, and preserve any other API permissions that workload needs.

Kubernetes permissions to manage Jobs/Deployments and GCS object permissions are separate. Setting this ServiceAccount on the Harness must also retain its required Kubernetes RBAC. Uploading k6 metrics, restricting accepted artifact references, and processing GCS input remain explicit application integration tasks for their respective owners.

## Verified deployment

Cloud Shell verification on 2026-11-09 confirmed bucket creation, both IAM bindings, and a completed `atlas-gcs-smoke` Job. Pod `atlas-gcs-smoke-8vf4k` uploaded and downloaded `gs://atlas-513600-artifacts/smoke/atlas-gcs-smoke-8vf4k/check.txt`; byte comparison passed. This verifies workload-identity upload/read access. Actual k6 uploads and Processor consumption require the application owners to wire in their adapters and Pod identity.
