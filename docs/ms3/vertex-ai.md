# Gemini through Vertex AI

The four ATLAS agents remain separate agents in agents-service. Their model calls
use the common `gemini_client` factory. Coordinator and Harness do not call the
model directly. This is Gemini inference through Vertex, not Agent Engine.

## Configuration

- `ATLAS_LLM_PROVIDER=vertex` selects Vertex with Application Default Credentials.
- `ATLAS_VERTEX_PROJECT=atlas-513600`
- `ATLAS_VERTEX_LOCATION=global` (global endpoint; no regional processing guarantee)
- `ATLAS_VERTEX_MODEL=gemini-3.5-flash-lite`
- Set `ATLAS_REQUEST_UNDERSTANDING`, `ATLAS_PLANNING`, `ATLAS_PROVISIONING`, and
  `ATLAS_ANALYSIS` to `gemini` (explicit modes do not fall back to offline rules).
- `/readyz` reports selected provider, model and each agent's implementation.
  It reports configuration/readiness, not a continuous Vertex availability test.
- Local default remains `developer`, using `GEMINI_API_KEY` and `GEMINI_MODEL`.
- Model allowlist and existing timeouts/retries still apply. Vertex usage is billed
  to the project. An allowlist is not a spending cap; configure project budgets
  and quotas separately. No secret key is required or stored by this change.

## GCP identity and deployment

The cluster's workload pool is `atlas-513600.svc.id.goog`. Kubernetes ServiceAccount
`atlas/atlas-agents-vertex` has `roles/aiplatform.user` via this IAM principal:

```
principal://iam.googleapis.com/projects/137413154615/locations/global/workloadIdentityPools/atlas-513600.svc.id.goog/subject/ns/atlas/sa/atlas-agents-vertex
```

Vertex API and this binding were configured on 2026-11-13. This identity has no
additional Kubernetes RBAC permissions. Only agents-service should use it.

After review/merge, build the agents image from the merged commit, tag with its
SHA, push to Artifact Registry, and deploy its digest. Apply the service account
and strategic merge patch in `infra/kubernetes/vertex` with that image update in
one rollout. The patch must not be applied to an old image lacking provider support.
Keep existing deployment settings (Mongo history, resources, probes) intact.
Check rollout readiness and `/readyz`, then run a small end-to-end campaign.
The existing characterization-only limitation noted for the Gemini planner still
needs end-to-end evaluation before claiming capacity-search support.

The main application was NOT switched during setup; deployment follows PR review.
Rollback the deployment to its prior image, identity and environment together.
The dedicated IAM binding and service account can remain unused or be removed.

## Verification (2026-11-13)

- 135 agents-service unit tests passed, including Vertex vs Developer routing,
  missing project rejection, no API key passed to Vertex, and direct adapters.
- An isolated GKE pod using `atlas-agents-vertex`, the existing agents image's
  `/home/app/.venv/bin/python`, and Google Gen AI SDK generated `OK` from
  `gemini-3.5-flash-lite` on Vertex (`global`, project `atlas-513600`).
- Request: `Reply with exactly OK`; max output 16 tokens; timeout 30 seconds;
  SDK attempts 1. Pod deadline 180 seconds. Test pod removed afterward.
- First smoke attempt used system Python (SDK absent); corrected to app virtualenv.
- This verifies real Workload Identity + Vertex inference, not all agent prompts
  or an end-to-end experiment. No running campaign was started or changed.

References: [Google Gen AI SDK](https://github.com/googleapis/python-genai),
[model documentation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash-lite).
