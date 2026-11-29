# CI/CD setup state

Target remains `atlas-513600`, as requested. No training infrastructure is changed.

As of November 29, 2026, billing and the GitHub environment blockers are resolved.
Cloud permissions are applied and `CD_ENABLED=true`. The branch still needs review
and merge into `main`; the first live GitHub-to-GKE deployment has not run.

## Created and configured

- Branch `codex/ms4-ci-cd` is published and GitHub Actions runs on its pushes.
- [GitHub CI run 45748868884](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/45748868884)
  passed backend, frontend, container and aggregate checks. Deployment correctly skipped.
- [Final code verification run 45749287427](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/45749287427)
  also passed all CI jobs at commit `6f6204d`.
- After merging current main (`45c68a4`) into this branch,
  [run 46301514211](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/46301514211)
  passed all CI checks: 846 backend tests, 10 Docker tests, 92.67% backend coverage,
  frontend checks/build, all four images and the existing HTTP smoke test.
- Dedicated deploy account: `atlas-github-deployer@atlas-513600.iam.gserviceaccount.com`.
- Dedicated build account: `atlas-ci-builder@atlas-513600.iam.gserviceaccount.com`.
- Workload Identity Pool: `projects/137413154615/locations/global/workloadIdentityPools/atlas-github`.
- OIDC provider: the same path plus `/providers/github`.
- Provider requires repository ID `1390148335`, ref `refs/heads/main`, subject
  `repo:SaketSaumya/AC215_SAYJJ:environment:production`, and reusable workflow
  `SaketSaumya/AC215_SAYJJ/.github/workflows/deploy.yml@refs/heads/main`.
- Repository variables name the provider, both accounts and existing source bucket
  `atlas-513600_cloudbuild`. `CD_ENABLED=true` enables CD for successful main pushes.
- Security Token Service (`sts.googleapis.com`) is enabled; IAM Credentials was already enabled.

## Approved permission grants and application status

The user explicitly approved all nine IAM grants and the namespace RBAC. All nine
grants and namespace RBAC are now applied. A separate read-only bucket metadata
permission was also added: the Google CLI requires it before uploading build source.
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
| Build account | `roles/artifactregistry.writer` | Repository `atlas-images`, `us-east1` only | Push application images | Applied |
| Deploy account | `projects/atlas-513600/roles/atlasBuildBucketMetadata` (`storage.buckets.get` only) | Bucket `atlas-513600_cloudbuild` only | Build CLI's source bucket metadata check | Applied |

Kubernetes grants are separately defined in
[`github-deployer-rbac.yaml`](../infra/kubernetes/application/github-deployer-rbac.yaml):
read/watch/patch the four application deployments, list/read pods, and execute
preflight/health commands in pods within namespace `atlas`. Pod-exec permission
is namespace-wide because Kubernetes RBAC cannot scope it by deployment label;
it can execute code with a pod's workload credentials. This is not cluster-admin.

Read-only checks using Kubernetes user impersonation verified that the deployer
can execute the coordinator health check and observe rollouts. The health check
returned `{"status":"ok"}`. Deployment patch and pod-exec authorization checks pass;
direct Secret-read authorization is denied. No application image was changed.

## Resolved account-owner dependencies

### Billing

GCP now reports `billingEnabled: true`. The existing `atlas-dev-cluster` is
`RUNNING`; all four application deployments are available. The `atlas-images`
Artifact Registry repository is accessible. Billing was restored outside this
setup work; no different account was attached by this automation.

### GitHub environment

The owner created `production`. Its API configuration was verified: custom branch
policies are enabled and there is exactly one allowed branch, `main`. For future
recreation, the equivalent administrator API requests are:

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

## Remaining release step

Review and merge `codex/ms4-ci-cd`. A successful main CI run then authenticates
through the restricted GitHub OIDC provider, builds images and performs deployment.
The OIDC/Cloud Build path cannot be validated from this feature branch because the
provider deliberately only accepts the main production workflow.

No live rollout has been attempted and `main` has not been changed by this setup
work. Code synchronization pulled the team's main changes into this branch only.
Continuous training remains separate work; test cases remain owned by their authors.
