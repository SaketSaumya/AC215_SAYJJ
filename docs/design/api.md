# REST API

The FastAPI service is the only way into ATLAS for the frontend and for scripts. It stores intent (requests, answers, approvals, stop requests) and serves results. It never runs campaign steps ([code-structure.md](code-structure.md#1-runtime-view)). FastAPI also generates an OpenAPI description at `/docs`, which is the machine-readable form of this document.

Base path: `/api/v1`.

## Ownership

**Every member builds the API endpoints for their own components.** Each group of endpoints lives in its own FastAPI router file under `atlas/api/routers/`, and that file belongs to the component owner, who also writes its tests. Saumya owns the shared parts: the app, conventions, authentication, error handling and pagination helpers (`atlas/api/app.py`, `deps.py`, `errors.py`). Routers only read through repositories and record user intent; they never call agents or harness components.

| Router | Endpoints | Owner |
|---|---|---|
| `health.py`, `auth.py` | `/healthz`, `/readyz`, `/auth/*`, `/me` | Saumya |
| `campaigns.py` | create, list, detail, events, approve, decline, stop, final report | Saumya |
| `admin.py` | kill switch, all campaigns | Saumya |
| `clarification.py` | messages, spec versions, validation results | Jiaqing |
| `targets.py`, `deployments.py`, `documents.py` | targets, the campaign's deployment, RAG documents | Akul |
| `experiments.py` | campaign plan, experiments, executions, artifacts | Jiayu |
| `analysis.py`, `policy.py` | evidence, estimates, analyses and stop decisions, policy decisions, platform policy | Yuanke |

## Conventions

| Topic | Rule |
|---|---|
| Format | JSON bodies; responses use the contract models from [contracts.md](contracts.md) where they exist |
| Authentication | Session cookie `atlas_session` (`HttpOnly`, `SameSite=Lax`) or `Authorization: Bearer <token>`. All endpoints except `/healthz`, `/readyz` and `/auth/*` require a session |
| Authorization | Users see only their own campaigns, targets and documents. Endpoints marked **admin** require `role = admin` |
| Pagination | `?limit=` (default 20, maximum 100) and `?cursor=` (opaque); responses include `next_cursor` |
| Errors | `{"error": {"code": "...", "message": "...", "details": {...}}}` |
| Long work | Endpoints that start work return `202 Accepted` with the campaign; progress comes from polling |

| Status | Code examples | When |
|---|---|---|
| 400 | `BAD_REQUEST` | Malformed input |
| 401 | `UNAUTHENTICATED` | No session or an expired one |
| 403 | `FORBIDDEN` | Another user's resource; not an admin |
| 404 | `NOT_FOUND` | |
| 409 | `INVALID_STATE`, `STALE_SPEC_VERSION` | For example approving when the campaign is not awaiting approval, or approving an old version |
| 422 | `VALIDATION_ERROR` | Body does not match the schema |
| 429 | `TOO_MANY_CAMPAIGNS` | Per-user concurrent campaign limit reached |

## Endpoints

### Health and authentication (Saumya)

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/healthz` | | `200 {"status": "ok"}` if the process is alive |
| GET | `/readyz` | | `200` if the database is reachable, otherwise `503` |
| POST | `/auth/dev-login` | `{"email": "dev@atlas.local"}` (only when `AUTH_MODE=dev`) | `200 User` and sets the cookie |
| POST | `/auth/google` | `{"id_token": "..."}` (later, `AUTH_MODE=google`) | `200 User` and sets the cookie |
| POST | `/auth/logout` | | `204`; revokes the session |
| GET | `/me` | | `200 User` |

```json
// User
{"id": "…", "email": "dev@atlas.local", "display_name": "Dev User", "role": "user"}
```

### Campaigns (Saumya)

| Method | Path | Body | Response | Allowed in status |
|---|---|---|---|---|
| POST | `/campaigns` | `CreateCampaign` | `202 CampaignDetail` (status `understanding`) | |
| GET | `/campaigns` | `?status=&limit=&cursor=` | `200 {items: [CampaignSummary], next_cursor}` | any |
| GET | `/campaigns/{id}` | | `200 CampaignDetail` | any |
| POST | `/campaigns/{id}/approve` | `{"spec_version": 2}` | `200 CampaignDetail` | `awaiting_approval`, version must be the latest accepted one |
| POST | `/campaigns/{id}/decline` | `{"reason": "..."}` | `200 CampaignDetail` (status `stopped`; nothing was deployed) | `awaiting_approval` |
| POST | `/campaigns/{id}/stop` | `{"reason": "..."}` | `202 CampaignDetail` | any active status; repeating it is harmless |
| GET | `/campaigns/{id}/events` | `?after=<seq>&limit=` | `200 {items: [CampaignEvent], last_seq}` | any |
| GET | `/campaigns/{id}/report` | | `200 FinalReport` | final statuses (`409` otherwise) |

### Clarification and specification (Jiaqing)

| Method | Path | Body | Response | Allowed in status |
|---|---|---|---|---|
| GET | `/campaigns/{id}/messages` | | `200 [Message with data]` | any |
| POST | `/campaigns/{id}/messages` | `{"content": "...", "spec_patch": {...}?}` | `202 CampaignDetail` (back to `understanding`) | `needs_clarification` |
| GET | `/campaigns/{id}/specs` | | `200 [SpecVersion]` (spec, understanding result, validation result) | any |
| GET | `/campaigns/{id}/specs/{version}` | | `200 SpecVersion` | any |

### Targets, deployments and documents (Akul)

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/targets` | | `200 {items: [Target], next_cursor}`: approved targets plus the user's own |
| GET | `/targets/{id}` | | `200 Target` |
| POST | `/targets` | `{"name", "target": TargetSpec}` | `201 Target` (`approved = false` unless admin) |
| POST | `/targets/{id}/approve` | | `200 Target` (**admin**) |
| GET | `/campaigns/{id}/deployment` | | `200 Deployment` (status, resources, ready time) |
| GET | `/documents` | `?target_id=` | `200 [Document]` |
| POST | `/documents` | multipart file + `target_id`, `doc_type` | `202 Document` (`status = pending`); optional for MS2, where the `ingest` command loads the corpus |

### Plan, experiments and executions (Jiayu)

| Method | Path | Response |
|---|---|---|
| GET | `/campaigns/{id}/plan` | `200 CampaignPlan` (current) and its history by round |
| GET | `/campaigns/{id}/experiments` | `200 [ExperimentView]` |
| GET | `/campaigns/{id}/executions/{execution_id}` | `200 ExecutionView` (ExecutionResult + evidence) |
| GET | `/campaigns/{id}/executions/{execution_id}/artifacts/{name}` | `307` redirect to a signed GCS URL (or a file stream locally) |

### Evidence, analysis and policy (Yuanke)

| Method | Path | Response |
|---|---|---|
| GET | `/campaigns/{id}/evidence` | `200 [ExperimentEvidence]`, filter `?validity=` |
| GET | `/campaigns/{id}/estimate` | `200 Estimate` (current, deterministic) |
| GET | `/campaigns/{id}/analyses` | `200 [AnalysisResult with StopDecision]` per round |
| GET | `/campaigns/{id}/policy-decisions` | `200 [PolicyDecision]` |
| GET | `/admin/policy` | `200 PlatformPolicy` (**admin**) |

### Payload examples

```json
// CreateCampaign: at least one of intent or spec
{
  "intent": "How many pizza recommendations per second can QuickPizza handle with p95 under 300 ms?",
  "target_id": "…",
  "spec": { "objective": {"type": "capacity"}, "constraints": {"execution": {"max_rps": 500}} }
}
```

```json
// CampaignDetail
{
  "id": "…", "title": "QuickPizza recommendation capacity", "status": "executing", "stop_reason": null,
  "iteration": 3, "created_at": "…", "updated_at": "…",
  "spec_version": 2, "approved_spec_version": 2,
  "validation": {"decision": "accepted", "errors": [], "warnings": []},
  "pending_questions": [],                          // ClarificationQuestion[] when needs_clarification
  "budget": {"experiments": {"limit": 12, "reserved": 1, "committed": 2}, "...": "..."},
  "deployment": {"status": "ready", "resources": {"cpu_cores": 1.0, "memory_mib": 512}},
  "plan": {"strategy": "coarse ramp, then bisection", "phase": "refine"},
  "current_execution": {"execution_id": "…", "experiment_id": "…", "attempt": 1, "status": "running", "rate_rps": 200, "started_at": "…"},
  "estimate": {"capacity": {"lower_rps": 300, "upper_rps": 400, "relative_width": 0.33}},
  "latest_analysis": {"summary": "…", "critic_feedback": {"verdict": "adjust", "comments": ["…"]}},
  "last_stop_decision": {"decision": "continue", "explanation": "interval 300-400 rps is wider than 10 %"},
  "health": "green",                                // green | amber | red, see user-interaction.md
  "last_event_seq": 4182
}
```

```json
// CampaignSummary (History screen)
{"id": "…", "title": "…", "status": "completed", "objective": "capacity", "target_name": "QuickPizza",
 "experiments": 7, "headline": "≈ 340 rps at p95 ≤ 300 ms", "health": "green", "created_at": "…", "finished_at": "…"}
```

```json
// ExperimentView: one per experiment, with its policy decisions, executions and evidence
{"experiment_id": "…", "iteration": 2, "hypothesis": "…", "rationale": "…",
 "load": { "executor": "constant-arrival-rate", "rate_rps": 250, "duration_s": 60 },
 "policy": [{"attempt": 1, "outcome": "approved", "violations": []}],
 "executions": [{"execution_id": "…", "attempt": 1, "status": "succeeded",
                 "evidence": {"measurement_validity": "valid", "slo_result": "pass", "...": "ExperimentEvidence"}}]}
```

```json
// FinalReport (contracts.md 3.11): evidence, estimate, uncertainty, limits
{"campaign_id": "…", "final_status": "completed", "stop_reason": "precision_reached",
 "estimate": {"capacity": {"lower_rps": 340, "upper_rps": 360, "point_rps": 350, "relative_width": 0.06}},
 "uncertainty": ["…"], "limits": ["…"], "findings": ["…"], "hypotheses": ["…"],
 "evidence": ["EvidenceSummary", "…"], "invalid": ["InvalidSummary", "…"], "budget_used": {"...": "..."}, "assumptions": ["…"]}
```

### Administration (Saumya, admin only)

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/admin/kill-switch` | | `200 {"launches_enabled": true, "updated_by", "updated_at"}` |
| PUT | `/admin/kill-switch` | `{"launches_enabled": false, "reason": "..."}` | `200`; the Supervisor stops all campaigns within seconds |
| GET | `/admin/campaigns` | `?status=` | `200` all users' campaigns |

## Polling contract for the UI

1. On page load: `GET /campaigns/{id}`, then `GET /campaigns/{id}/events?after=0`.
2. Every 2 seconds while the status is active: `GET /campaigns/{id}/events?after=<last_seq>`. When new events arrive, refetch `GET /campaigns/{id}` (and `/experiments` after `evidence.valid` or `evidence.invalid`).
3. Stop polling once the status is final; then fetch `/report`.
4. While in `needs_clarification` or `awaiting_approval`, poll every 5 seconds or wait for user input.
