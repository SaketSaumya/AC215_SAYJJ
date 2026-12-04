# Public frontend deployment

The public URL is a separate Cloud Run service; updating the GKE frontend does not
update it. The production pipeline now deploys the same verified frontend digest to
`atlas-frontend` in `europe-west1` after the four GKE rollouts and health checks pass.
The canonical public URL is
https://atlas-frontend-137413154615.europe-west1.run.app.

## Scoped setup

Run `bash scripts/ci/configure_cloud_run_iam.sh` once as the operator. It restores
three bindings from the previously approved production setup, all for
`atlas-github-deployer@atlas-513600.iam.gserviceaccount.com`:

| Scope | Grant | Purpose |
| --- | --- | --- |
| Existing Cloud Run service `europe-west1/atlas-frontend` | Existing custom role `atlasFrontendRelease`: `run.services.get/update`, `run.revisions.get/list` | Create a revision on this service, verify its digest and change traffic |
| Existing `atlas-frontend-runtime@atlas-513600.iam.gserviceaccount.com` | `roles/iam.serviceAccountUser` | Attach the dedicated runtime identity to new frontend revisions |
| Artifact Registry `us-east1/atlas-images` | `roles/artifactregistry.reader` | Read the frontend image being deployed |

The dedicated runtime account has no project roles. Cloud Run's service agent
handles image pulling and Direct VPC networking. The old runtime account has
project admin privileges; the pipeline is **not** granted access to that account.
No new service, staging environment, trust pool, secrets, log-reading permission,
operation-reading role, or notification channel is needed. Async updates are
reconciled through service/revision reads. Billing is unchanged.

References: [service identity](https://docs.cloud.google.com/run/docs/configuring/services/service-identity),
[Direct VPC permissions](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc),
[traffic migration](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration).

## Release and recovery

The existing GKE release entrypoint calls `scripts/ci/deploy_cloud_run.py deploy`.
It checks that the GKE frontend uses the build digest, records the public site's
current asset filenames and resolved serving revision, and reads the new asset
filenames from GKE. Existing traffic splits require operator coordination.

A unique `ci-RUN_ID-ATTEMPT` revision is created without traffic using the dedicated
runtime account. The update preserves the current port, environment, backend URL,
VPC configuration and public accessibility. After readiness and digest verification,
100% of traffic moves to the named revision. Public checks require the matching
JS/CSS asset filenames, accessible assets, healthy API, ready coordinator, Google
auth mode and no stub services. This checks the running public bundle, so a green
GKE-only deployment cannot conceal an old public UI.

On a release failure, the existing EXIT handler restores the recorded public
revision's traffic, attempts all touched GKE image restores, and verifies public
health and the old assets after GKE recovery. The failed workflow remains failed.
An unsuccessful recovery is reported as `rollback_failed`. Cloud Run recovery
restores serving traffic; the unused candidate revision remains for inspection.

Mutations are submitted once. Timeouts/transient responses are reconciled through
reads, not blindly retried. The public phase is bounded to ten minutes; public
verification to one minute. Total forward/recovery budgets are 30/17 minutes,
with a 75-minute job limit that also reserves the 20-minute Cloud Build budget.
Forced runner termination can still prevent in-job recovery.

The deployment artifact includes `cloud-run-release.json` (previous traffic and
assets, candidate revision, digest) and structured Cloud Run events alongside the
existing GKE evidence. `deploy_cloud_run.py plan` performs only preflight reads and
writes `reports/cloud-run-plan.json`; it does not change cloud resources.
