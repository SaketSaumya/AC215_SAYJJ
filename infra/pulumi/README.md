# ATLAS infrastructure with Pulumi

This Python Pulumi project defines the **GCP foundation** for ATLAS. It replaces the previous placeholder. It is separate from application CI/CD: Pulumi creates infrastructure; the existing release workflow deploys tested application images.

## Scope and ownership

| Mode | Behavior |
|---|---|
| `reference` (default) | Look up the existing GKE cluster, Artifact Registry repository and GCS bucket. No cloud resources, IAM bindings or APIs are created/updated. This does not import ownership. |
| `create` | Create a new, prefixed foundation in an explicitly selected existing GCP project. Billing must already be enabled. |

Create mode provisions:

- Required project APIs, without disabling them when the stack is removed.
- Dedicated VPC/subnet, separate non-overlapping pod/service ranges, private Google access, and Cloud Router/NAT for private-node egress.
- Regional GKE Autopilot cluster with private nodes, explicitly allowlisted control-plane IPv4 CIDRs, Regular release channel and Workload Identity.
- Dedicated node service account with `roles/container.defaultNodeServiceAccount` and repository-scoped image-reader access. No service-account keys or project Editor/Owner grant.
- Docker Artifact Registry repository and private, versioned artifact bucket with uniform access and public-access prevention.
- Non-secret outputs: project, region, cluster/repository/bucket names, and the gcloud connection command.

The code does **not** provision databases, Kubernetes Secrets, application Deployments/RBAC, Cloud Run, OAuth clients, GitHub WIF, the ML endpoint, or billing. Those remain in their existing runbooks. This is not a one-command clone of the entire production application. Workload identity access to the artifact bucket is configured separately for the application; node identities do not receive it automatically.

## Install and select a state backend

Prerequisites: Python 3.12, uv, the [Pulumi CLI](https://www.pulumi.com/docs/install/), gcloud, and an authorized GCP identity. Provider/test versions are pinned in `requirements.txt`.

```bash
cd infra/pulumi
uv venv --python 3.12
uv pip sync requirements.txt
# Uses browser-based application default credentials, not a downloaded service-account key.
gcloud auth application-default login
pulumi login
```

`pulumi login` uses Pulumi Cloud; choose the team's organization/backend before creating a shared stack. A separately provisioned, access-controlled GCS state backend is also supported (`pulumi login gs://YOUR_EXISTING_STATE_BUCKET`). Never use this stack's experiment-artifact bucket as its own state backend. Keep state and its encryption/passphrase/KMS configuration available to the team; do not commit state exports, credentials, plan files or local stack configs. The examples contain no secrets.

Pulumi state may contain resource metadata beyond exported outputs. Restrict backend access and use the backend's encryption/secret handling. No raw kubeconfig or access token is exported by this program.

## Existing ATLAS: reference only

```bash
pulumi stack init reference
cp Pulumi.reference.yaml.example Pulumi.reference.yaml
pulumi preview --diff
```

This looks up `atlas-dev-cluster`, `atlas-images`, and `atlas-513600-artifacts` in `atlas-513600/us-east1`. It needs read permissions and does not manage their lifecycle. Do not describe this as “production was provisioned by Pulumi.” When successful, an optional `pulumi up` records only provider/output state; it does not adopt the looked-up resources.

At implementation time, GKE access to `atlas-513600` was blocked by disabled billing. No successful cloud preview/apply is claimed. Restore access before capturing reference-mode evidence.

## Provision an isolated foundation

Use a **different stack** from reference mode. Choose a unique prefix and budget/quota-approved project. NAT, cluster, storage and future workloads can incur charges.

```bash
pulumi stack init demo
cp Pulumi.demo.yaml.example Pulumi.demo.yaml
# Edit project and replace the authorizedCidrs placeholder with your real operator/VPN public IPv4 /32.
# Review network ranges against existing project/VPN/peered networks.
pulumi preview --diff --save-plan demo.plan
# Review every planned create/update, especially the two additive IAM grants.
pulumi up --plan demo.plan
pulumi stack output
```

Creation requires an authorized infrastructure operator: API enablement, network/router/NAT and cluster creation, service-account creation/actAs, additive project node-role binding, repository/repository-IAM administration, and bucket creation. This PR does not grant those rights to GitHub or change existing application-deployer permissions.

Do not pass production resource names to create mode or switch a populated create stack to reference mode. Existing-name collisions are errors; they are not a migration strategy. Control-plane CIDRs must allow the actual operator/runner source address. A GitHub-hosted runner's changing address is not covered by a laptop `/32`; private/self-hosted connectivity or a reviewed network access solution is needed before using the existing CD workflow with this new cluster. Do not solve this by opening `0.0.0.0/0`.

After provisioning, connect with the output command and follow the [Kubernetes setup](../kubernetes/README.md), [database bootstrap](../kubernetes/databases/README.md), [artifact identity setup](../kubernetes/artifacts/README.md), and [application deployment](../kubernetes/application/README.md). Existing helpers/manifests include original production names and identities: review and parameterize them for the new cluster rather than applying them blindly. Configure CI variables only after the application, schema, identities and health checks are ready.

## Bringing existing resources under management

Reference mode deliberately performs no adoption. For an ownership migration:

1. Inventory actual settings and current owners after GCP access is restored. Back up existing state and data; pause conflicting infrastructure changes.
2. Create a separate adoption branch/stack whose declared arguments match the real resources. Keep `protect=True`; do not assume the create-mode topology matches the existing default network.
3. Use reviewed `pulumi import` operations with exact provider IDs and logical names. Review generated code rather than forcing the existing resource to match this demo.
4. Run `pulumi preview --refresh --diff`. Resolve every unexpected update/replacement; require a no-replacement plan before applying ownership changes.
5. Record which tool owns each resource. Keep application images under the existing CD workflow so two tools do not overwrite each other's deployments.

No automated import or production replacement is included in this PR.

## Protection and cleanup

Resources are protected by default, the cluster has provider deletion protection, and the bucket refuses force deletion. Pulumi refuses protected deletions/replacements. For a disposable stack only, inspect/back up its data, set `protectResources=false`, run a reviewed `pulumi up` to update protection, then inspect `pulumi destroy` before confirming. A nonempty bucket still blocks deletion; clean it only after explicit data-retention review. Shared project APIs remain enabled. Protection is not a backup.

## Tests and MS5 evidence

From the repository root:

```bash
uv venv --python 3.12
uv pip sync infra/pulumi/requirements.txt
.venv/bin/flake8 infra/pulumi
PYTHONPATH=infra/pulumi .venv/bin/python -m pytest -c infra/pulumi/pytest.ini infra/pulumi/tests -q
```

The separate **Pulumi infrastructure checks** workflow runs on relevant PRs/main pushes. It validates the dependency lock, lints code, and runs mocked Pulumi tests without GCP/Pulumi credentials or an apply step. It does not change branch-protection settings or automatically gate the separate application CD workflow. Tests cover the resource graph, identities, private storage, reference-only behavior and invalid/overlapping address ranges. Mock tests do not validate live quotas, permissions or provider-side behavior.

For MS5, retain the reviewed preview/apply output, commit, stack name, non-secret outputs and the resulting cloud inventory. Capture actual Kubernetes scaling separately. Until a live apply succeeds, describe this as implemented/tested infrastructure code, not an already Pulumi-managed production deployment.

References: [Pulumi unit testing](https://www.pulumi.com/docs/iac/guides/testing/unit/), [resource protection](https://www.pulumi.com/docs/iac/concepts/resources/options/protect/), [GKE Autopilot custom node identity](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/creating-an-autopilot-cluster).
