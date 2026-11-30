# Public teaching-staff entry point

- UI: https://atlas-frontend-137413154615.europe-west1.run.app/
- Interactive API reference: https://atlas-frontend-137413154615.europe-west1.run.app/docs
- OpenAPI JSON: https://atlas-frontend-137413154615.europe-west1.run.app/openapi.json
- Readiness: https://atlas-frontend-137413154615.europe-west1.run.app/readyz
- Liveness: https://atlas-frontend-137413154615.europe-west1.run.app/api/healthz

These URLs require no GCP login, VPN or port-forward. Sign in to the UI with
`dev@atlas.local` and any password to see the seeded user's demonstration campaigns.
This remains a course demonstration with development identity headers, not
production authentication. Do not enter private credentials or private workloads.

Cloud Run serves React and proxies the Coordinator API over Direct VPC egress
(`default` network/subnet, `private-ranges-only`). The Coordinator, agents, Harness,
databases and k6 jobs remain on GKE. The long-lived workflow runner and Kubernetes
executor are not migrated into request-scoped Cloud Run instances. This is a
Cloud Run public API gateway, not a Cloud Function or a serverless Coordinator.

The existing internal TCP load balancer is in `us-east1`, while Cloud Run is in
`europe-west1`. Its global-access annotation is required. The private IP currently
is `10.142.15.220`; deploy.sh reads it from Kubernetes rather than hardcoding it.
Only the frontend/API gateway is publicly exposed.

## Rebuild and deploy

Run from the repository root with authenticated gcloud and kubectl. This reuses
project `atlas-513600`, Artifact Registry `atlas-images`, and the running GKE stack.
The source upload is limited to `src/frontend` and its `.gcloudignore` rules.

```bash
gcloud builds submit src/frontend --config infra/cloud-run/cloudbuild.json \
  --substitutions=_VERSION=YOUR_UNIQUE_VERSION --project atlas-513600 --region us-east1
gcloud artifacts docker images describe \
  us-east1-docker.pkg.dev/atlas-513600/atlas-images/atlas-frontend:YOUR_UNIQUE_VERSION \
  --project atlas-513600 --format='value(image_summary.fully_qualified_digest)'
bash infra/cloud-run/deploy.sh 'FULL_DIGEST_URL_FROM_PREVIOUS_COMMAND'
```

Pass the full digest URL printed by the describe command to deploy.sh, once
(do not append another `@sha256:`). Deployment enables unauthenticated public
invocation and limits frontend scaling to three instances; the backend keeps
its own execution constraints. Infrastructure charges remain separate from
campaign budgets.

Users sign in with Google. The page is public, but the coordinator accepts only
people allowed by the `atlas-sign-in` ConfigMap (see
[../kubernetes/application/README.md](../kubernetes/application/README.md#sign-in)).
deploy.sh sets `ATLAS_DEV_USER_HEADER` and `ATLAS_DEV_ROLE_HEADER` to empty
values, so nginx drops the development headers. The Cloud Run URLs are the OAuth
client's authorised JavaScript origins and the coordinator's `ATLAS_PUBLIC_ORIGINS`;
a new URL must be added to both.

Before a rollout, save the current revision for rollback:

```bash
gcloud run services describe atlas-frontend --project atlas-513600 --region europe-west1 \
  --format='value(status.latestReadyRevisionName)'
# If needed, route back to the saved revision:
gcloud run services update-traffic atlas-frontend --project atlas-513600 \
  --region europe-west1 --to-revisions=SAVED_REVISION=100
```

## Real bounded verification

```bash
ATLAS_SMOKE_ID_TOKEN=$(gcloud auth print-identity-token \
  --impersonate-service-account=SMOKE_SERVICE_ACCOUNT_EMAIL \
  --audiences=OAUTH_CLIENT_ID --include-email) \
python3 scripts/smoke_public.py \
  --base https://atlas-frontend-137413154615.europe-west1.run.app \
  --output /tmp/atlas-public-smoke
```

The script first checks that `/readyz` reports `auth_mode: google`, then signs in with the service account's
Google ID token (the account must be listed in the coordinator's `ATLAS_SERVICE_SIGN_IN`) and sends the public
`Origin` on every request. Against a deployment that still uses development sign-in, add `--allow-dev-mode` and
leave out the token.

This creates and approves a real pinned QuickPizza campaign only after verifying
the normalized spec's limits: 10 RPS, one experiment, 20 seconds per experiment,
60 seconds total runtime and $1 application budget. It saves readiness, request,
normalized spec, final report, history, events, experiments and deployment records.
It requests campaign stop on failure or timeout. Check cleanup using:

```bash
kubectl --context gke_atlas-513600_us-east1_atlas-dev-cluster -n atlas-targets \
  get deployments,pods,services
```

The current Gemini planner supports `performance_characterization` with an
explicit target RPS. Capacity search is not implemented by these prompts; asking
for capacity without a target RPS can finish with `INSUFFICIENT_INFORMATION`
without running k6. Use the bounded request in
`docs/ms3/evidence/cloud-request.json` for a supported complete demonstration.
The separate fine-tuned Vertex endpoint is not required by this Gemini workflow.

On the public `run.app` host, `/healthz` returned a Google HTML 404 before the
request reached the application; use `/api/healthz` for public liveness.
`/readyz` remains the workflow configuration check. The real campaign smoke test
verifies dependencies more thoroughly than this configuration-only readiness response.
