# Public Cloud Run verification — 2026-11-14 (America/New_York)

Teaching staff entry point: https://atlas-frontend-137413154615.europe-west1.run.app/

Use `dev@atlas.local` and any password for the development sign-in. No Google
Cloud account, VPN or kubectl tunnel is needed. Interactive API documentation:
https://atlas-frontend-137413154615.europe-west1.run.app/docs

## Changes deployed

The existing public Cloud Run gateway was already connected to the GKE
Coordinator through Direct VPC egress and the globally accessible private load
balancer. Public API traffic was healthy at inspection; no backend network
failure was reproduced. FastAPI `/docs`, `/redoc` and `/openapi.json` were incorrectly
served as React HTML. Explicit proxy routes now expose the real documentation
and schema. `/api/healthz` provides public liveness because `/healthz` returned a
Google HTML 404, while the backend's own `/healthz` returned 200.

Final Cloud Run revision: `atlas-frontend-00005-45c`, 100% traffic.
Image: `us-east1-docker.pkg.dev/atlas-513600/atlas-images/atlas-frontend@sha256:71569ad74b8a7218f37c0bed584c9fac6a574597939dcfc93ac2324f6f0a1cef`.
Cloud Build: `a8b30b78-b0fc-4e5c-913e-2ae09b0690ce`, SUCCESS.
Pre-change revision for rollback: `atlas-frontend-00003-mlg`.
Frontend maximum instance count is now three.

Rebuild, deployment, rollback and verification commands are in
[infra/cloud-run](../../infra/cloud-run/README.md). Backend workflows and Kubernetes
execution remain on GKE; Cloud Run hosts the public frontend/API gateway.

## Real public end-to-end result

Campaign: [7cc9b17a-8e0c-494f-b02a-99abf4d55599](https://atlas-frontend-137413154615.europe-west1.run.app/#/campaigns/7cc9b17a-8e0c-494f-b02a-99abf4d55599).

The smoke test created and approved a campaign entirely through public HTTPS.
Before approval it checked the normalized limits: 10 RPS, concurrency at most 5,
one experiment, at most 20 seconds per experiment, 60 seconds total runtime,
and $1 campaign budget. It exercised request understanding, validation, Gemini
planning, policy approval, target provisioning, Kubernetes k6 execution, result
processing, analysis, cleanup and report retrieval.

| Check | Result |
| --- | --- |
| Final status | FINISHED / OBJECTIVE_REACHED |
| Offered / achieved load | 10 / 10 RPS |
| Measurement duration / warmup | 10 / 5 seconds |
| Measured requests | 100, all HTTP 200 |
| p95 latency / error rate | 2.6801 ms / 0% |
| Evidence quality | VALID |
| Target deployments, pods, services after cleanup | None |
| Final public routes | `/`, `/docs`, `/redoc`, `/openapi.json`, `/readyz`, `/api/healthz`, `/api/v1/targets`: 200 with expected content |
| Report and history after Cloud Run revision change | Still accessible |

Evidence: [public-access-20261114](evidence/public-access-20261114/), including the
normalized spec, report, history, events, deployment records, HTTP checks,
Cloud Run revision and cleanup inventory. The verification script's initial
history assertion used the wrong field (`status` instead of `quality` for VALID);
the assertion was corrected and the completed campaign was rechecked with
`--check`, without creating another load test.

## Scope and limits

This verifies one real fixed-RPS characterization through the public gateway,
not every feature or large/concurrent loads. The Gemini planner explicitly
supports `performance_characterization` with a supplied target RPS. Earlier
capacity-search tasks stopped with `INSUFFICIENT_INFORMATION` because that
objective is unsupported by its current prompts, not because Cloud Run was
unreachable. That feature remains unimplemented. The fine-tuned Vertex endpoint
is a separate deployment and was not started by this change.

Development sign-in and client-supplied identity/role headers remain unsuitable
for production authentication. No private credentials were submitted in the
test. Browser automation was unavailable, so page delivery, API behavior and
compiled frontend build were checked, but interactive visual clicks were not.
