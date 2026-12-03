# REST API

The public FastAPI API, hosted in the coordinator container, is the only way into ATLAS for the frontend and for scripts. It stores intent (requests, answers, approvals, stop requests) and serves results. Its request handlers never run campaign steps; the coordinator workflow runtime handles them ([code-structure.md](code-structure.md#1-runtime-view)). FastAPI also generates an OpenAPI description at `/docs`, which is the machine-readable form of this document.

Base path: `/api/v1`.

## Ownership

**Every member builds the API endpoints for their own components.** Each group of endpoints lives in its own FastAPI router file under `src/coordinator-service/atlas_coordinator/api/routers/`, and that file belongs to the component owner, who also writes its tests. Saumya owns the shared parts: the app, conventions, authentication, error handling and pagination helpers (`src/coordinator-service/atlas_coordinator/api/app.py`, `deps.py`, `errors.py`). Routers only read through repositories and record user intent; they never call agents or harness components.

| Router | Endpoints | Owner |
|---|---|---|
| `health.py`, `auth.py` | `/healthz`, `/readyz`, `/readyz/campaigns`, `/readyz/schema`, `/auth/*`, `/me` | Saumya |
| `campaigns.py` | create, list, detail, events, approve, decline, stop, final report | Saumya |
| `admin.py` | kill switch, all campaigns, running-endpoint allowlist | Saumya |
| `flows.py` | `POST /api/v1/flows/draft`: draft or repair a user flow with the Flow Drafting agent, for review; creates nothing ([user-flows.md](user-flows.md#atlas-drafts-the-flow)) | Saumya |
| `clarification.py` | messages and answers, request draft, spec versions, validation results | Jiaqing (Remi) |
| `targets.py`, `deployments.py`, `documents.py` | targets, per-round deployments (manifests, status, endpoint), RAG documents (optional) | Akul |
| `experiments.py` | planning results with critiques, experiments, runs, artifacts | Lareina (Jiayu) |
| `analysis.py`, `policy.py` | evidence, estimate, analysis feedback, stop decisions, policy decisions, platform policy | Yuanke |

## Conventions

| Topic | Rule |
|---|---|
| Format | JSON bodies; responses use the contract models from [contracts.md](contracts.md) where they exist |
| Authentication | `ATLAS_AUTH_MODE=dev` (default): the `X-Dev-User` / `X-Dev-Role` headers pick the user. `ATLAS_AUTH_MODE=google`: a Google ID token starts a server-side session in the `__Host-atlas_session` cookie (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`; 12 hours, ends after 1 hour idle); the `X-Dev-*` headers are ignored, and POST, PUT, PATCH and DELETE under `/api/` must carry an `Origin` from `ATLAS_PUBLIC_ORIGINS`. All endpoints except `/healthz`, `/readyz`, `/readyz/campaigns`, `/readyz/schema` and `/auth/*` require a session |
| Authorization | Users see only their own campaigns, targets and documents. Endpoints marked **admin** require `role = admin`. In google mode the role is decided on every request from `ATLAS_ADMIN_EMAILS`, and `ATLAS_ALLOWED_SIGN_IN` (emails, or `@domain` for a Google Workspace domain) is also checked on every request; only Gmail addresses, Workspace accounts and service accounts can match either list |
| Pagination | `?limit=` (default 20, maximum 100) and `?cursor=` (opaque); responses include `next_cursor` |
| Errors | `{"error": {"code": "...", "message": "...", "details": {...}}}` |
| Long work | Endpoints that start work return `202 Accepted` with the campaign; progress comes from polling |

| Status | Code examples | When |
|---|---|---|
| 400 | `BAD_REQUEST` | Malformed input |
| 401 | `NOT_SIGNED_IN`, `INVALID_TOKEN`, `EMAIL_NOT_VERIFIED` | No session or an expired one; a sign-in token that could not be verified |
| 403 | `FORBIDDEN`, `SIGN_IN_NOT_ALLOWED`, `CROSS_SITE_REQUEST` | Another user's resource; not an admin; an account not on `ATLAS_ALLOWED_SIGN_IN`; a write from another origin |
| 404 | `NOT_FOUND` | |
| 409 | `INVALID_STATE`, `STALE_SPEC_VERSION`, `EMAIL_IN_USE` | For example approving when the campaign is not awaiting approval, or approving an old version; signing in with an email another account already has |
| 422 | `VALIDATION_ERROR` | Body does not match the schema |
| 429 | `TOO_MANY_CAMPAIGNS`, `TOO_MANY_REQUESTS` | Per-user concurrent campaign limit reached; too many sign-in attempts from one client |
| 503 | `SIGN_IN_UNAVAILABLE` | Google's signing keys could not be fetched |

## Endpoints

### Health and authentication (Saumya)

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/healthz` | | `200 {"status": "ok"}` if the process is alive |
| GET | `/readyz` | | `200 {"status", "stubbed_services", "workflow", "auth_mode"}` |
| GET | `/readyz/campaigns` | | `200 {"active_campaigns"}`: the number of running campaigns, for deployment checks (a rollout waits for 0). No sign-in; not forwarded by nginx, and kept apart from `/readyz` so probes never query the database |
| GET | `/readyz/schema` | | `200 {"revisions": [...]}`: actual database Alembic revisions for comparison with the incoming release. Returns 503 for unavailable or memory-only storage. No sign-in; not forwarded by nginx, and separate from regular probes |
| GET | `/auth/config` | | `200 {"mode": "dev" \| "google", "google_client_id"}`: which sign-in the UI shows |
| GET | `/auth/nonce` | | google mode: `200 {"nonce"}` and a 5-minute `__Host-atlas_nonce` cookie; the nonce goes to Google Identity Services and comes back inside the ID token. `404` in dev mode |
| POST | `/auth/google` | `{"credential": "<Google ID token>"}` | google mode: `200 User` and sets the session cookie. `401 INVALID_TOKEN` (signature, issuer, audience, expiry, or nonce), `401 EMAIL_NOT_VERIFIED`, `403 SIGN_IN_NOT_ALLOWED`, `409 EMAIL_IN_USE`, `429 TOO_MANY_REQUESTS`, `503 SIGN_IN_UNAVAILABLE`. Service accounts in `ATLAS_SERVICE_SIGN_IN` may sign in without a nonce. `404` in dev mode |
| POST | `/auth/logout` | | `204`; in google mode revokes the session and clears the cookie |
| POST | `/auth/dev-login` | `{"email": "dev@atlas.local"}` | dev mode: `200 User`. `404` in google mode |
| GET | `/me` | | `200 User`; `401 NOT_SIGNED_IN` without a live session |

```json
// User
{"id": "…", "email": "dev@atlas.local", "display_name": "Dev User", "role": "user"}
```

### Campaigns (Saumya)

| Method | Path | Body | Response | Allowed in status |
|---|---|---|---|---|
| POST | `/campaigns` | `CreateCampaign` | `202 CampaignDetail` (status `ACTIVE`, phase `UNDERSTANDING`) | |
| GET | `/campaigns` | `?status=&phase=&limit=&cursor=` | `200 {items: [CampaignSummary], next_cursor}` | any |
| GET | `/campaigns/{id}` | | `200 CampaignDetail` | any |
| POST | `/campaigns/{id}/approve` | `{"spec_version": 2}` | `200 CampaignDetail` | phase `AWAITING_APPROVAL`; version must be the latest accepted one |
| POST | `/campaigns/{id}/decline` | `{"reason": "..."}` | `200 CampaignDetail` (status `CANCELLED`; nothing was deployed) | phase `AWAITING_APPROVAL` |
| POST | `/campaigns/{id}/stop` | `{"reason": "..."}` | `202 CampaignDetail` | status `ACTIVE`; repeating it is harmless |
| GET | `/campaigns/{id}/events` | `?after=<seq>&limit=` | `200 {items: [CampaignEvent], last_seq}` | any |
| GET | `/campaigns/{id}/report` | | `200 FinalReport` | status `FINISHED`, `FAILED` or `CANCELLED` (`409` otherwise) |

### Clarification and specification (Jiaqing / Remi)

| Method | Path | Body | Response | Allowed in status |
|---|---|---|---|---|
| GET | `/campaigns/{id}/messages` | | `200 [Message with data]` | any |
| POST | `/campaigns/{id}/messages` | `{"content": "...", "spec": {...}?}` (this round's text and JSON) | `202 CampaignDetail` (back to `UNDERSTANDING`, next round) | phase `NEEDS_INPUT` |
| GET | `/campaigns/{id}/draft` | | `200 RequestDraft` (round, fields found, missing fields) | any |
| GET | `/campaigns/{id}/specs` | | `200 [SpecVersion]` (spec, defaults applied, validation result) | any |
| GET | `/campaigns/{id}/specs/{version}` | | `200 SpecVersion` | any |

### Targets, deployments and documents (Akul)

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/targets` | | `200 {items: [Target], next_cursor}`: approved targets plus the user's own |
| GET | `/targets/{id}` | | `200 Target` |
| POST | `/targets` | `{"name", "type", "link", "service"?}` | `201 Target` (`approved = false` unless admin) |
| POST | `/targets/{id}/approve` | | `200 Target` (**admin**) |
| GET | `/campaigns/{id}/deployments` | | `200 [Deployment]` per round: status, resources, endpoint, cleanup time |
| GET | `/campaigns/{id}/deployments/{deployment_id}/manifests` | | `200` approved YAML bundle and its hash |
| GET | `/documents` | `?target_id=` | `200 [Document]` |
| POST | `/documents` | multipart file + `target_id`, `doc_type` | `202 Document` (`status = pending`); optional for MS2, where the `ingest` command loads the corpus |

### Planning, experiments and runs (Lareina / Jiayu)

| Method | Path | Response |
|---|---|---|
| GET | `/campaigns/{id}/planning` | `200 [PlanningResult with critiques]` by iteration |
| GET | `/campaigns/{id}/experiments` | `200 [ExperimentView]` |
| GET | `/campaigns/{id}/runs/{run_id}` | `200 ExecutionRecord` (+ evidence) |
| GET | `/campaigns/{id}/runs/{run_id}/artifacts/{name}` | `307` redirect to a signed GCS URL (or a file stream locally) |

### Evidence, analysis and policy (Yuanke)

| Method | Path | Response |
|---|---|---|
| GET | `/campaigns/{id}/evidence` | `200 [ExperimentEvidence]`, filter `?quality=` |
| GET | `/campaigns/{id}/estimate` | `200 Estimate` (current, deterministic) |
| GET | `/campaigns/{id}/feedback` | `200 [AnalysisResult]` per experiment (findings, hypotheses, recommendations, uncertainties) |
| GET | `/campaigns/{id}/stop-decisions` | `200 [StopDecision]` per round |
| GET | `/campaigns/{id}/policy-decisions` | `200 [PolicyDecision]` |
| GET | `/admin/policy` | `200 PlatformPolicy` (**admin**) |

### Payload examples

```json
// CreateCampaign: at least one of intent or spec
{
  "intent": "How many pizza recommendations per second can QuickPizza handle with p95 under 300 ms?",
  "target_id": "…",
  "spec": {"objective": {"type": "CAPACITY"}, "constraints": {"execution": {"max_rps": 500}}, "target": {"service": {"cpu_cores": 1.0}}}
}
```

```json
// CampaignDetail
{
  "id": "…", "title": "QuickPizza recommendation capacity",
  "status": "ACTIVE", "phase": "EXECUTING", "stop_reason": null, "iteration": 3,
  "spec_version": 2, "approved_spec_version": 2,
  "validation": {"type": "ACCEPTED", "issues": []},
  "pending_questions": [],                          // when phase is NEEDS_INPUT
  "remaining_budget": {"experiments": 9, "runtime_seconds": 1320, "llm_tokens": 151000},
  "current_experiment": {"experiment_id": "…", "status": "RUNNING",
                         "service": {"cpu_cores": 1.0, "memory_mib": 512, "replicas": 1},
                         "load": {"executor": "constant-arrival-rate", "rate_rps": 250}},
  "current_run": {"run_id": "…", "attempt": 1, "status": "RUNNING", "started_at": "…"},
  "deployment": {"status": "READY", "service_endpoint": "http://svc-1a2b3c4d.atlas-c-3f2a9c1e.svc.cluster.local:3333"},
  "estimate": {"capacity": {"lower_rps": 300, "upper_rps": 400, "relative_width": 0.33}},
  "latest_feedback": {"findings": ["…"], "recommendations": ["…"]},
  "last_stop_decision": {"decision": "CONTINUE", "explanation": "interval 300-400 rps is wider than 10 %"},
  "health": "green",                                // green | amber | red, see user-interaction.md
  "last_event_seq": 4182
}
```

```json
// CampaignSummary (History screen)
{"id": "…", "title": "…", "status": "FINISHED", "stop_reason": "OBJECTIVE_REACHED", "objective": "CAPACITY",
 "target_name": "QuickPizza", "experiments": 7, "headline": "≈ 350 rps at p95 ≤ 300 ms", "health": "green",
 "created_at": "…", "finished_at": "…"}
```

```json
// ExperimentView: one per experiment, with justification, runs, evidence and feedback
{"experiment_id": "…", "iteration": 2, "status": "FINISHED",
 "spec": {"service": {"cpu_cores": 1.0, "memory_mib": 512}, "load": {"rate_rps": 250, "duration_seconds": 60}, "hypothesis": "…"},
 "justification": {"rationale": "…"},
 "runs": [{"run_id": "…", "attempt": 1, "status": "SUCCEEDED", "policy": "APPROVED",
           "evidence": {"execution_status": "SUCCEEDED", "quality": {"status": "VALID"},
                        "slo_results": [{"status": "PASS"}], "...": "ExperimentEvidence"}}],
 "feedback": {"findings": ["…"], "hypotheses": ["…"], "recommendations": ["…"]}}
```

```json
// FinalReport (contracts.md section 12): evidence, estimate, uncertainty, limits
{"campaign_id": "…", "status": "FINISHED", "stop_reason": "OBJECTIVE_REACHED",
 "estimate": {"capacity": {"lower_rps": 340, "upper_rps": 360, "point_rps": 350, "relative_width": 0.06}},
 "uncertainty": ["…"], "limits": ["…"], "findings": ["…"], "hypotheses": ["…"],
 "experiments": ["ExperimentView", "…"], "budget_used": {"...": "..."}, "defaults_applied": ["…"]}
```

### Administration (Saumya, admin only)

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/admin/kill-switch` | | `200 {"launches_enabled": true, "updated_by", "updated_at"}` |
| PUT | `/admin/kill-switch` | `{"launches_enabled": false, "reason": "..."}` | `200`; the Supervisor stops all campaigns within seconds |
| GET | `/admin/campaigns` | `?status=` | `200` all users' campaigns |
| GET | `/admin/endpoints` | | `200 {"editable", "items": [AllowlistEntry]}`: each entry's `origin` and `source` (`config` from `ATLAS_ALLOWED_ENDPOINTS`, or `admin` with `added_by`, `added_at`, `note`) |
| POST | `/admin/endpoints` | `{"url", "note"?}` | `201 AllowlistEntry`; `422 INVALID_ENDPOINT` (not an origin, already allowed); `403 ALLOWLIST_READ_ONLY` where editing is off |
| DELETE | `/admin/endpoints` | `?origin=` | `200 {"removed"}`; `422` for a configured entry or one not on the list; `403 ALLOWLIST_READ_ONLY` |
| DELETE | `/admin/users/{user_id}/sessions` | | google mode: `200 {"user_id", "revoked_sessions"}`; the user must sign in again. `404` in dev mode |

## Internal service APIs (draft)

**Update (2026-10-16).** The request and provisioning rows below use the shared contracts that Remi and Akul implemented (`shared/contracts/atlas_contracts`); the coordinator already calls them through these routes, with built-in stubs until the service bootstraps expose them. The other rows are still drafts.

Only the coordinator's public API (above) is reachable from outside. `agents-service` and `harness-service` expose internal APIs that only `coordinator-service` calls, and that the Supervisor calls for cleanup. Request and response bodies are the `shared/contracts` models. These routes are a **draft for the owners to agree** ([open issue 29](open-issues.md#29-four-container-runtime-integration-2026-10-13)); service-to-service authentication is required before deployment.

**Conventions.**
- Base path `/internal/v1`.
- Header `X-Campaign-Id`, plus `Idempotency-Key` on every write.
- Time limits: 45 s for agent calls, 10 s for harness calls.
- Long operations (deployments, runs) return `202` with an ID and are polled; repeating the same idempotency key returns the existing operation.
- Agent calls carry `X-Token-Allowance` and return the model usage (`AgentCallRecord`s) next to the result, so the Coordinator can record it.

**`agents-service`**

| Method | Path | Body → response | Owner |
|---|---|---|---|
| POST | `/internal/v1/request-understanding` | `CampaignRequest` → `RequestUnderstandingResult` (`atlas_contracts.request`) | Jiaqing (Remi) |
| POST | `/internal/v1/planning` | `PlanningContext` → `PlanningResult` | Lareina (Jiayu) |
| POST | `/internal/v1/provisioning` | `ProvisioningContext` → `ProvisioningResult` (`atlas_contracts.provisioning`; Compose) | Akul |
| POST | `/internal/v1/analysis` | `AnalysisContext` → `AnalysisResult` | Yuanke |
| POST | `/internal/v1/flow-drafting` | `FlowDraftRequest` → `FlowDraftResult` (`atlas_contracts.flow_draft`) | Saumya |
| GET | `/healthz`, `/readyz` | | integration owner TBD |

**`harness-service`**

| Method | Path | Body → response | Owner |
|---|---|---|---|
| POST | `/internal/v1/request-validation` | `{request_id, user_id, specs, total_budget_usd}` → `CampaignValidationResult` | Jiaqing (Remi) |
| POST | `/internal/v1/policy/decisions` | `PolicyCheckInput` → `PolicyDecision` (idempotent on `experiment_id` + `attempt`) | Yuanke |
| POST | `/internal/v1/provisioning/authorize` | `{context, proposal}` → `AuthorizedProvisioning`; `422` when the worker rejects the proposal | Akul |
| POST | `/internal/v1/deployments` | `AuthorizedProvisioning` → `ProvisioningWorkerResult` (`DEPLOYING` or `READY`; idempotent on `campaign_id` + `deployment_id`) | Akul |
| GET | `/internal/v1/deployments/{campaign_id}/{deployment_id}` | → `ProvisioningWorkerResult` (`get_status`; poll until `READY` or `FAILED`) | Akul |
| DELETE | `/internal/v1/deployments/{campaign_id}/{deployment_id}` | → `ProvisioningWorkerResult` with `DELETED` (`cleanup`; safe to repeat) | Akul |
| POST | `/internal/v1/runs` | `AuthorizedPlan` + `target_endpoint` → `202` `ExecutionHandle` (idempotent on `run_id`) | Lareina (Jiayu) |
| GET | `/internal/v1/runs/{run_id}` | → `ExecutionRecord` (status, and results when finished) | Lareina (Jiayu) |
| POST | `/internal/v1/runs/{run_id}/cancel` | `{"reason"}` → `CancellationReceipt` | Lareina (Jiayu) |
| POST | `/internal/v1/evidence` | `ResultProcessingInput` → `ExperimentEvidence` (idempotent on `run_id`) | Yuanke |
| POST | `/internal/v1/cleanup/orphans` | `{"active_campaign_ids": […]}` → `{"deleted": n}` | Akul |
| POST | `/internal/v1/endpoints` | `ProvisioningContext` → `ProvisioningWorkerResult` (`external`; READY when allowlisted and healthy) | Saumya |
| GET | `/internal/v1/endpoints` | → `{"items": [origin]}` (the whole allowlist) | Saumya |
| GET | `/internal/v1/endpoint-allowlist` | → `{"editable", "items": [AllowlistEntry]}` | Saumya |
| POST | `/internal/v1/endpoint-allowlist` | `AddAllowedEndpoint` → `201 AllowlistEntry` (`403` when not editable, `422` invalid) | Saumya |
| POST | `/internal/v1/endpoint-allowlist/remove` | `RemoveAllowedEndpoint` → `{"removed"}` | Saumya |
| GET | `/healthz`, `/readyz` | | integration owner TBD |

## Polling contract for the UI

1. On page load: `GET /campaigns/{id}`, then `GET /campaigns/{id}/events?after=0`.
2. Every 2 seconds while the status is active: `GET /campaigns/{id}/events?after=<last_seq>`. When new events arrive, refetch `GET /campaigns/{id}` (and `/experiments` after `evidence.recorded`).
3. Stop polling once the status is no longer `ACTIVE`; then fetch `/report`.
4. While in phase `NEEDS_INPUT` or `AWAITING_APPROVAL`, poll every 5 seconds or wait for user input.
