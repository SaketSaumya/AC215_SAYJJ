# CI/CD deployment configuration

## Deployment gate

`CD_ENABLED=true`. A merge to `main` runs CI and, if successful, starts deployment.
The coordinator schema-status bootstrap is complete: the release preflight passes
through the restricted deployer identity with Google sign-in, no active campaigns
and database revision `0002_google_sign_in`.
The first complete GitHub OIDC → Cloud Build → GKE workflow run remains unverified
until the pipeline PR is merged; the operator bootstrap verified Cloud Build,
coordinator rollout and the restricted Service-proxy checks.

Bootstrap source: `1672dc6a88a8448c2eaa60c9349ffade9fca33f5`;
Cloud Build: `c369d3be-12d0-4090-9c45-0998aab30722` (`us-east1`);
coordinator digest: `sha256:e57e112b51555bafe4635b1b91bb07df9bdb9739b15623cae01671e8a36e019a`.
Only the coordinator image changed; no database migration or permission expansion
was needed. See [the release procedure](ci-cd.md#bootstrap-and-schema-changing-releases).

## Resources and variables

| Setting | Value |
| --- | --- |
| GitHub repository | `SaketSaumya/AC215_SAYJJ` (ID `1390148335`) |
| GitHub environment | `production`, selected branch `main` only |
| `GCP_PROJECT` | `atlas-513600` (number `137413154615`) |
| `GCP_REGION` / `IMAGE_REPOSITORY` | `us-east1` / `atlas-images` |
| `GKE_CLUSTER` / `GKE_LOCATION` / `GKE_NAMESPACE` | `atlas-dev-cluster` / `us-east1` / `atlas` |
| `GCP_DEPLOY_SERVICE_ACCOUNT` | `atlas-github-deployer@atlas-513600.iam.gserviceaccount.com` |
| `GCP_BUILD_SERVICE_ACCOUNT` | `atlas-ci-builder@atlas-513600.iam.gserviceaccount.com` |
| `GCP_BUILD_SOURCE_BUCKET` | `atlas-513600_cloudbuild` |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | `projects/137413154615/locations/global/workloadIdentityPools/atlas-github/providers/github` |

Identity variables and `CD_ENABLED` are repository Actions variables. `CD_ENABLED`
must be repository-level because the caller evaluates it before entering the
production environment. Project/region/cluster defaults are in `deploy.yml`.

The OIDC provider accepts only repository ID `1390148335`, ref `refs/heads/main`,
subject `repo:SaketSaumya/AC215_SAYJJ:environment:production`, and reusable workflow
`SaketSaumya/AC215_SAYJJ/.github/workflows/deploy.yml@refs/heads/main`.
No service-account keys are used. IAM Credentials and Security Token Service APIs
are enabled; billing and the existing cluster/registry are available.

## IAM grants

Reproducible setup: [`configure_gcp_iam.sh`](../scripts/ci/configure_gcp_iam.sh).

| Principal | Role | Scope |
| --- | --- | --- |
| Restricted repository federation identity | `roles/iam.workloadIdentityUser` | Deploy account |
| Deploy account | `roles/iam.serviceAccountUser` | Build account |
| Deploy account | `roles/cloudbuild.builds.editor` | Project |
| Deploy account | `roles/container.clusterViewer` | Project |
| Deploy account | `roles/serviceusage.serviceUsageConsumer` | Project |
| Build account | `roles/logging.logWriter` | Project |
| Deploy account | `roles/storage.objectCreator` | Source bucket |
| Build account | `roles/storage.objectViewer` | Source bucket |
| Deploy account | Custom `atlasBuildBucketMetadata` (`storage.buckets.get` only) | Source bucket |
| Build account | `roles/artifactregistry.writer` | `atlas-images` repository |

## Kubernetes authorization

[`github-deployer-rbac.yaml`](../infra/kubernetes/application/github-deployer-rbac.yaml)
limits namespace `atlas` access to:

- Get/list/watch/patch the four named application Deployments.
- GET `services/proxy` for exactly `coordinator:9000` and `frontend:3000`.

No pod listing or execution permission is granted. No database Service proxy or
direct Secret read is granted. Service-proxy GET permits any GET path on those two
Services, so application authentication still protects private API routes. Image
replacement itself remains privileged: the deployer controls code running with
the application's workload permissions.

The live Role was updated and verified through coordinator/frontend proxy reads,
with pod-exec authorization denied. This manifest replaces the earlier pod-exec
rule when applied; retain the Role name so upgrades remove the obsolete permission.
