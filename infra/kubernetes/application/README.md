# Cloud application rollout

These are strategic merge patches for the existing `atlas` Deployments, not
standalone Deployments. They preserve database Secret references, service URLs,
probes and platform settings. Harness uses Recreate and one replica because its
persistent execution registry is single-owner. Do not scale it above one.

Build from a clean tracked-source archive of the desired commit. The three Python
images use repository-root build context; frontend uses `src/frontend`.
`cloudbuild.json` accepts `_SOURCE_SHA` and publishes commit-tagged images.
Only tracked `src`, `shared` and `.dockerignore` are required in the build source;
never submit a workspace containing credentials or runtime artifacts.

Before switching services, confirm no active campaigns, save private rollback
snapshots, and check database migrations. Apply the existing artifact service
account, executor RBAC, provisioning RBAC and `harness-runtime.yaml`. Do not
reinitialize databases or replace Secrets.

For each Deployment, combine its image **digest** from the successful Cloud Build
result with its patch and apply once:

- Harness: `harness-patch.yaml`
- Coordinator: `coordinator-patch.yaml`
- Agents: `../vertex/agents-patch.yaml`
- Frontend: new image digest, existing `ATLAS_API_URL` retained

Wait for all rollouts. Check agents `/readyz` reports Vertex and all four Gemini
modes, coordinator `/readyz` has no stubs, and Harness is ready with its PVC.
The target default is 0.5 CPU / 1024 MiB, chosen to avoid Autopilot resource
adjustment. Harness independently checks the actual admitted target resources.

Open the cloud UI using:

```sh
kubectl --context gke_atlas-513600_us-east1_atlas-dev-cluster \
  -n atlas port-forward service/frontend 3002:3000
```

Visit http://localhost:3002. This is a tunnel to GKE, not the local Compose stack.
Keep the command running. Reconnect after frontend Pod replacement. Services are
internal-only; public HTTPS ingress remains separate platform work.

Start with a registry image pinned by digest, explicit port and a small fixed-rate
campaign. Uploaded image tar files are not supported by Kubernetes provisioning.
Private workload credentials should not be used until the executor's Secret-based
script path is implemented; current k6 scripts live in ConfigMaps.

Rollback: restore the previous image, environment and service account together
from the private deployment snapshot. Keep database and Harness PVCs intact.
