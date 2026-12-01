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

## Sign-in

The coordinator runs with Google sign-in (`coordinator-patch.yaml`). Who may sign in, who is an administrator and
which service account the public smoke test uses are kept in the `atlas-sign-in` ConfigMap, created on the cluster
so that no email address is stored in this repository. Before applying the coordinator patch, run the database
migrations to head (`0002_google_sign_in` adds the columns sign-in uses) and create the ConfigMap; the coordinator
does not start without it:

```sh
kubectl --context gke_atlas-513600_us-east1_atlas-dev-cluster -n atlas create configmap atlas-sign-in \
  --from-literal=ATLAS_ALLOWED_SIGN_IN='@WORKSPACE_DOMAIN,EXTRA_ACCOUNT@gmail.com' \
  --from-literal=ATLAS_ADMIN_EMAILS='ADMIN_ONE@...,ADMIN_TWO@...' \
  --from-literal=ATLAS_SERVICE_SIGN_IN='atlas-smoke@atlas-513600.iam.gserviceaccount.com'
```

To change a list, replace the ConfigMap (`create ... --dry-run=client -o yaml | kubectl apply -f -`) and restart
the coordinator (`kubectl rollout restart deployment/atlas-coordinator`). The lists are checked on every request, so a
removed person is signed out at their next request after the restart.

Google sign-in also needs the OAuth consent screen (Google Auth Platform, project `atlas-513600`) to be published.
In Testing status, only the test users listed there can sign in, whatever `ATLAS_ALLOWED_SIGN_IN` says. Once the
frontend is deployed, set **Branding → Application home page** to the Cloud Run URL and **Application privacy policy
link** to `<Cloud Run URL>/privacy.html` (served by the frontend), then **Audience → Publish app**. ATLAS requests
only the basic sign-in scopes, so publishing needs no Google verification.

For each Deployment, combine its image **digest** from the successful Cloud Build
result with its patch and apply once:

- Harness: `harness-patch.yaml`
- Coordinator: `coordinator-patch.yaml` (after the `atlas-sign-in` ConfigMap exists)
- Agents: `../vertex/agents-patch.yaml`
- Frontend: new image digest, existing `ATLAS_API_URL` retained; `ATLAS_DEV_USER_HEADER` and `ATLAS_DEV_ROLE_HEADER` set to empty values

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
