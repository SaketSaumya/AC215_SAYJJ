# CI/CD setup state and remaining approvals

Target remains `atlas-513600`, as requested. No training infrastructure is changed.

## Created and configured

- Branch `codex/ms4-ci-cd` is published and GitHub Actions runs on its pushes.
- [GitHub CI run 45748868884](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/45748868884)
  passed backend, frontend, container and aggregate checks. Deployment correctly skipped.
- [Final code verification run 45749287427](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/45749287427)
  also passed all CI jobs at commit `6f6204d`.
- Dedicated deploy account: `atlas-github-deployer@atlas-513600.iam.gserviceaccount.com`.
- Dedicated build account: `atlas-ci-builder@atlas-513600.iam.gserviceaccount.com`.
- Workload Identity Pool: `projects/137413154615/locations/global/workloadIdentityPools/atlas-github`.
- OIDC provider: the same path plus `/providers/github`.
- Provider requires repository ID `1390148335`, ref `refs/heads/main`, subject
  `repo:SaketSaumya/AC215_SAYJJ:environment:production`, and reusable workflow
  `SaketSaumya/AC215_SAYJJ/.github/workflows/deploy.yml@refs/heads/main`.
- Repository variables name the provider, both accounts and existing source bucket
  `atlas-513600_cloudbuild`. `CD_ENABLED=false` keeps incomplete setup inactive.
- Security Token Service (`sts.googleapis.com`) is enabled; IAM Credentials was already enabled.

## Approved permission grants and application status

The user explicitly approved all nine IAM grants and the namespace RBAC. Eight
IAM grants have been applied and verified. The Artifact Registry grant is blocked
by billing, and namespace RBAC has not been applied because the cluster is unreachable.
The idempotent setup script is
[`scripts/ci/configure_gcp_iam.sh`](../scripts/ci/configure_gcp_iam.sh).

| Principal | Role | Resource | Purpose | Status |
| --- | --- | --- | --- | --- |
| Federated identity for repository ID `1390148335`, subject to the provider restrictions above | `roles/iam.workloadIdentityUser` | Deploy account only | Keyless GitHub impersonation | Applied |
| Deploy account | `roles/iam.serviceAccountUser` | Build account only | Submit builds as the dedicated builder | Applied |
| Deploy account | `roles/cloudbuild.builds.editor` | Project `atlas-513600` | Submit and inspect builds | Applied |
| Deploy account | `roles/container.clusterViewer` | Project `atlas-513600` | Obtain cluster metadata/credentials | Applied |
| Deploy account | `roles/serviceusage.serviceUsageConsumer` | Project `atlas-513600` | Use enabled Google APIs | Applied |
| Build account | `roles/logging.logWriter` | Project `atlas-513600` | Write build logs | Applied |
| Deploy account | `roles/storage.objectCreator` | Bucket `atlas-513600_cloudbuild` only | Upload tracked build source | Applied |
| Build account | `roles/storage.objectViewer` | Bucket `atlas-513600_cloudbuild` only | Read build source | Applied |
| Build account | `roles/artifactregistry.writer` | Repository `atlas-images`, `us-east1` only | Push application images | Billing blocks application |

Kubernetes grants are separately defined in
[`github-deployer-rbac.yaml`](../infra/kubernetes/application/github-deployer-rbac.yaml):
read/watch/patch the four application deployments, list/read pods, and execute
preflight/health commands in pods within namespace `atlas`. Pod-exec permission
is namespace-wide because Kubernetes RBAC cannot scope it by deployment label;
it can execute code with a pod's workload credentials. This is not cluster-admin.

These privileges permit building executable code and changing the running
application. Approval applies to these exact identities, roles and resources.

## Account-owner actions that current credentials cannot perform

### Billing

GCP reports `billingEnabled: false` for `atlas-513600`, linked to billing account
`01888D-066689-4FEBF6`. The active account `akul.mangal@gmail.com` cannot inspect
that billing account. A billing administrator must restore billing through
[the project's billing page](https://console.cloud.google.com/billing/linkedaccount?project=atlas-513600).
No attempt was made to attach another billing account or enable new spending.
GKE and Artifact Registry reject access while billing is disabled, so the current
cluster/repository state and Kubernetes permissions cannot yet be verified.
The saved Kubernetes context was also tried directly with the installed GKE auth
plugin; its endpoint `34.26.94.87` timed out. No cluster mutations were attempted.

### GitHub environment

The connected GitHub account `akulmangal` has push access, but not repository admin
or maintain access. Creating `production` returned HTTP 404 from GitHub. A repo
administrator must create it with a deployment branch rule allowing **main only**.
This can be done in Settings → Environments, or using these exact API requests
from an administrator's authenticated shell:

```bash
printf '%s' '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}' |
  gh api --method PUT repos/SaketSaumya/AC215_SAYJJ/environments/production --input -
printf '%s' '{"name":"main","type":"branch"}' |
  gh api --method POST repos/SaketSaumya/AC215_SAYJJ/environments/production/deployment-branch-policies --input -
```

If the repository owner's GitHub plan does not support environments for private
repositories, GitHub will report that separately; do not remove the main/production
identity restrictions to get past that limitation. Repository variables already
provide the identity configuration to the environment.

## Finish after account access is restored

1. Rerun the approved IAM setup script to apply the remaining repository writer
   grant; the previously applied bindings are idempotent.
2. Verify the existing GKE cluster and Artifact Registry repository are present;
   apply the reviewed namespace RBAC manifest using an authorized cluster identity.
3. Verify `production` exists and permits only the `main` branch.
4. Set repository variable `CD_ENABLED=true`.
5. Merge the reviewed branch. A successful main CI run then performs deployment.

Do not enable CD or merge merely to test unfinished setup. No live rollout has
been attempted and `main` has not been changed by this setup work.
