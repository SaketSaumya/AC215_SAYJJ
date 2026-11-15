# Milestone 3 — Serverless Deployment
## 1. Public access

No GCP account, VPN or kubectl port-forward is required to use these URLs.

| Resource | Public URL |
| --- | --- |
| Application | https://atlas-frontend-137413154615.europe-west1.run.app/ |
| Interactive API documentation | https://atlas-frontend-137413154615.europe-west1.run.app/docs |
| OpenAPI schema | https://atlas-frontend-137413154615.europe-west1.run.app/openapi.json |
| Liveness | https://atlas-frontend-137413154615.europe-west1.run.app/api/healthz |
| Readiness | https://atlas-frontend-137413154615.europe-west1.run.app/readyz |

For the UI demonstration, sign in with `dev@atlas.local` and any password to
see the seeded user's campaigns. This is development sign-in, not production
identity verification. Use public demonstration workloads and do not enter
private credentials.

## 2. Deployment architecture and configuration

```text
Browser / curl / teaching staff
          |
          | public HTTPS
          v
Cloud Run: atlas-frontend (europe-west1)
  React + nginx frontend/API gateway
          |
          | Direct VPC egress, private-ranges-only
          v
GKE internal TCP load balancer (us-east1, global access enabled)
          |
          v
Coordinator API + workflow runner
          |-- Agents: understanding, planning, provisioning, analysis
          |-- Harness: Kubernetes target provisioning and k6 execution
          |-- PostgreSQL: campaign state
          `-- MongoDB: evidence and history
```

Cloud Run hosts the public frontend and API gateway. API business logic and
background workflows remain on GKE; this deployment does not move the
Coordinator or the separate fine-tuned prediction server into Cloud Run.
The long-running workflow runner and Kubernetes executor continue to use their
existing GKE resources and identities.

| Parameter | Configuration |
| --- | --- |
| GCP project | `atlas-513600` |
| Cloud Run service / region | `atlas-frontend` / `europe-west1` |
| Container port | `3000` |
| CPU / memory | 1 vCPU / 512 MiB |
| Minimum / maximum revision instances | 0 / 3 |
| Request timeout | 300 seconds |
| Public ingress | `all`; invoker IAM check disabled |
| Direct VPC egress | Network `default`, subnet `default`, `private-ranges-only` |
| Backend URL | `ATLAS_API_URL=http://10.142.15.220:9000` at verification; deployment script discovers the current private IP |
| GKE cluster / region / namespace | `atlas-dev-cluster` / `us-east1` / `atlas` |
| Private load balancer | `coordinator-internal`, TCP port `9000`, global access enabled |
| Artifact Registry | `us-east1-docker.pkg.dev/atlas-513600/atlas-images` |

The Cloud Run minimum instance setting allows the gateway to scale to zero.
GKE, the internal load balancer and other resources retain their own costs and
lifecycle. Because Cloud Run and the load balancer are in different regions,
the load balancer's global-access annotation is required.

The deployment sources are:

- [Cloud Build configuration](infra/cloud-run/cloudbuild.json): builds and publishes the frontend image.
- [Internal load balancer manifest](infra/cloud-run/coordinator-internal.yaml): exposes the Coordinator privately.
- [Deployment script](infra/cloud-run/deploy.sh): applies the internal Service, discovers its IP and deploys Cloud Run using an immutable image digest.
- [Frontend nginx template](src/frontend/nginx/default.conf.template): serves React and proxies API and documentation routes.

## 3. Rebuild and redeploy

Run from the repository root. Deployment requires the Google Cloud CLI,
`kubectl`, the GKE authentication plugin, and permissions to build/publish images,
update Cloud Run, use the VPC and update the existing GKE Service. Public API
consumers do not need these tools or permissions.

These commands reuse the existing GKE backend, Artifact Registry repository and
databases; they are not a fresh installation of the entire cloud infrastructure.

### Authenticate and connect to the existing cluster

```bash
gcloud auth login
gcloud config set project atlas-513600

gcloud services enable \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  compute.googleapis.com container.googleapis.com \
  --project atlas-513600

gcloud container clusters get-credentials atlas-dev-cluster \
  --region us-east1 --project atlas-513600
```

### Save the current revision for rollback

```bash
PREVIOUS_REVISION=$(gcloud run services describe atlas-frontend \
  --project atlas-513600 --region europe-west1 \
  --format='value(status.latestReadyRevisionName)')
printf '%s\n' "$PREVIOUS_REVISION"
```

### Build and deploy the gateway

The build context is limited to `src/frontend`; do not upload credentials or
runtime artifacts. Choose a new image tag for each build.

```bash
VERSION="ms3-public-$(date -u +%Y%m%d-%H%M%S)"

gcloud builds submit src/frontend \
  --config infra/cloud-run/cloudbuild.json \
  --substitutions="_VERSION=$VERSION" \
  --project atlas-513600 --region us-east1

IMAGE_DIGEST=$(gcloud artifacts docker images describe \
  "us-east1-docker.pkg.dev/atlas-513600/atlas-images/atlas-frontend:$VERSION" \
  --project atlas-513600 \
  --format='value(image_summary.fully_qualified_digest)')

bash infra/cloud-run/deploy.sh "$IMAGE_DIGEST"
```

The script explicitly enables public invocation, configures Direct VPC egress,
and points nginx at the private Coordinator. It preserves the existing databases
and backend deployments.

### Inspect the deployed service or roll back

```bash
gcloud run services describe atlas-frontend \
  --project atlas-513600 --region europe-west1 \
  --format='yaml(status.url,status.latestReadyRevisionName,status.conditions,status.traffic)'

# Only if rollback is needed, in the same shell where PREVIOUS_REVISION was saved:
gcloud run services update-traffic atlas-frontend \
  --project atlas-513600 --region europe-west1 \
  --to-revisions="${PREVIOUS_REVISION}=100"
```

The verified deployment is revision `atlas-frontend-00005-45c`, using image
`us-east1-docker.pkg.dev/atlas-513600/atlas-images/atlas-frontend@sha256:71569ad74b8a7218f37c0bed584c9fac6a574597939dcfc93ac2324f6f0a1cef`.
See the saved [Cloud Run deployment record](docs/ms3/evidence/public-access-20261114/cloud-run.json).

## 4. Call and verify the public API

The API uses JSON. Health and read-only requests below require no authentication.
The complete endpoints and input/output formats are in the
[API reference](docs/ms3/api.md) and the public `/docs` page.

```bash
export BASE="https://atlas-frontend-137413154615.europe-west1.run.app"
export ID="7cc9b17a-8e0c-494f-b02a-99abf4d55599"

curl -i "$BASE/api/healthz"
curl -sS "$BASE/readyz"
curl -fSs "$BASE/api/v1/targets" | jq .

curl -fSs "$BASE/api/v1/campaigns/$ID" \
  | jq '{id,status,phase,stop_reason}'

curl -fSs "$BASE/api/v1/campaigns/$ID/history" \
  | jq '.[] | {status,quality,achieved_rps,p95_latency_ms,error_rate,status_codes}'

curl -fSs "$BASE/api/v1/campaigns/$ID/report" | jq .
```

Expected liveness: HTTP 200 with `{"status":"ok"}`.
Expected readiness: `{"status":"ready","stubbed_services":[],"workflow":true}`.
The public host's `/healthz` path returned a Google HTML 404; use `/api/healthz`.
Readiness reports workflow configuration; the real campaign below verifies the
execution dependencies.

### Run a new complete campaign

```bash
python3 scripts/smoke_public.py \
  --base "$BASE" \
  --output /tmp/atlas-public-smoke
```

This submits a pinned QuickPizza image, waits for request understanding and
validation, verifies the normalized constraints, approves the campaign, and
checks the final report and valid experiment history. The limits are 10 RPS,
one experiment, at most 20 seconds per experiment, 60 seconds total experiment
runtime and a $1 application campaign budget. Infrastructure charges are
separate. On success, the script prints `PASS` and the campaign URL; it saves
request, campaign, report, history, events and deployment records in the output
directory. It requests stop if the test fails or times out.

To recheck an existing completed campaign without creating another load test:

```bash
python3 scripts/smoke_public.py \
  --base "$BASE" --output /tmp/atlas-public-recheck --check "$ID"
```

### Verified results — November 14, 2026 (America/New_York)

| Check | Observed result |
| --- | --- |
| Public liveness and readiness | HTTP 200; workflow enabled; no stubbed services |
| Public documentation and API routes | Expected HTML/JSON, HTTP 200 |
| Campaign | `7cc9b17a-8e0c-494f-b02a-99abf4d55599` |
| Completion | `FINISHED`, `DONE`, `OBJECTIVE_REACHED` |
| Evidence | `VALID` |
| Offered / achieved load | 10 / 10 RPS |
| Measurement / warmup | 10 / 5 seconds |
| Requests / error rate | 100 HTTP 200 responses / 0% |
| p95 latency | 2.6801 ms |
| Target cleanup | No remaining target Deployments, Pods or Services |
| Report after gateway redeployment | Still accessible |

Saved machine-readable evidence is in
[docs/ms3/evidence/public-access-20261114/](docs/ms3/evidence/public-access-20261114/).
The [verification report](docs/ms3/public-access-verification.md) explains the
measurement and cleanup checks.

A subsequent manual verification run returned `PASS` for campaign
`7122f765-0478-4cae-99ca-b35e2e521551`.
Its output directory is `/tmp/atlas-public-smoke`; that run's local output has
not been included in the repository evidence folder.

This verifies fixed-RPS performance characterization. Capacity search is not
supported by the current Gemini planner prompts and is outside this deployment
change. The separate fine-tuned Vertex prediction endpoint is not started by
this deployment or needed by this demonstrated Gemini workflow.

## 5. Access deployment logs

Cloud Run collects gateway request and container logs in Cloud Logging.

```bash
gcloud logging read \
  'resource.type="cloud_run_revision" AND resource.labels.service_name="atlas-frontend" AND resource.labels.location="europe-west1"' \
  --project atlas-513600 --freshness=1h --limit=30 --format=json
```

In Google Cloud Console, open **Logging → Logs Explorer**, select project
`atlas-513600`, and use the same filter. Backend logs use `k8s_container` in
namespace `atlas`; see [logging documentation](docs/ms3/logging.md).

## 6. Deployment evidence

### Public API response using curl

The screenshot below shows a curl request retrieving the final campaign report
through the public API gateway. Campaign
`7cc9b17a-8e0c-494f-b02a-99abf4d55599` completed with `FINISHED`,
`OBJECTIVE_REACHED` and `VALID` evidence. The report records 10 achieved RPS,
a 0% error rate and a p95 latency of approximately 2.68 ms.

![Public API curl response showing the completed campaign report](docs/ms3/images/cloud-run-public-api-curl.png)

### Complete public end-to-end verification

A separate execution of `scripts/smoke_public.py` created campaign
`7122f765-0478-4cae-99ca-b35e2e521551` and progressed through preparation,
execution and cleanup to `FINISHED / DONE`. The final `PASS` output includes
the public Cloud Run URL, demonstrating verification through the deployed
HTTPS entry point.

![Public Cloud Run end-to-end smoke test finishing with PASS](docs/ms3/images/cloud-run-e2e-pass.png)

Deployment configuration and redeployment commands are documented in
Section 3. Machine-readable verification records for the first campaign are
available in [the evidence folder](docs/ms3/evidence/public-access-20261114/).
