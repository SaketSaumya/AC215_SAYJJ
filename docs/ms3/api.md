# API reference

ATLAS exposes two HTTP APIs:

1. **[ATLAS REST API](#1-atlas-rest-api)**: the Coordinator's public API. Clients create and approve load-test campaigns through it and read the agents' results. The agents call Gemini through Vertex AI.
2. **[Request-extraction prediction API](#2-request-extraction-prediction-api)**: the fine-tuned Qwen2.5-1.5B model. It turns a user message into a load-test request JSON and is served from a Vertex AI endpoint.

## 1. ATLAS REST API

The Coordinator hosts the API with FastAPI. The frontend and every script use it; no client calls the agents or the Harness directly. The full design, with every endpoint and its owner, is in [docs/design/api.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/api.md). FastAPI also serves the OpenAPI description at `/docs` on the Coordinator.

| Where | Base URL |
|---|---|
| Public Cloud Run gateway (teaching staff) | `https://atlas-frontend-137413154615.europe-west1.run.app` — no GCP login or port-forward needed. Interactive reference at `/docs`, schema at `/openapi.json`. |
| GKE (`atlas-dev-cluster`, namespace `atlas`) | `http://localhost:3002` after `kubectl --context gke_atlas-513600_us-east1_atlas-dev-cluster -n atlas port-forward service/frontend 3002:3000`. The frontend's nginx forwards `/api/` to the Coordinator. |
| Local Docker Compose | `http://localhost:3000` (through the frontend) or `http://localhost:9000` (the Coordinator directly; OpenAPI at `http://localhost:9000/docs`) |

The GKE backend services are internal. A separate Cloud Run frontend exposes the application at https://atlas-frontend-137413154615.europe-west1.run.app/ and proxies `/api/` to the Coordinator through an internal load balancer. Direct cluster access and port-forwarding require a Google account with access to project `atlas-513600`. Cloud Run hosts the frontend/API gateway; the Coordinator workflow runner remains on GKE. See [rebuild, deploy and verify](../../infra/cloud-run/README.md). Public liveness uses `/api/healthz`; `/healthz` returns a platform 404 on the public host. Public readiness is `/readyz`.

**Sign-in.** The current build uses development sign-in. A request without headers acts as the seeded user `dev-user`; `X-Dev-User: <id>` acts as another user and `X-Dev-Role: admin` opens the admin endpoints. The owner check uses this client-supplied identity, and the admin role bypasses it. This is development behavior, not secure authentication; restrict external access or replace it with verified authentication before production use.

**Errors.** `{"error": {"code": "...", "message": "...", "details": {...}}}` with status 400, 401, 403, 404, 409 (`INVALID_STATE`, `STALE_SPEC_VERSION`), 422 (`VALIDATION_ERROR`) or 429 (`TOO_MANY_CAMPAIGNS`).

### Endpoints

| Method | Path | What it does |
|---|---|---|
| GET | `/healthz`, `/readyz` | Liveness; readiness, with the list of stubbed services (empty in a full deployment) |
| POST | `/api/v1/campaigns` | Create a campaign from a natural-language intent and an optional partial spec. Returns `202` with the campaign; Request Understanding runs next |
| GET | `/api/v1/campaigns`, `/api/v1/campaigns/{id}` | List campaigns; one campaign's status, phase, pending questions, budget and current estimate |
| POST | `/api/v1/campaigns/{id}/messages` | Answer the agent's questions when the phase is `NEEDS_INPUT` (`{"content": "..."}`) |
| GET | `/api/v1/campaigns/{id}/draft`, `/specs`, `/specs/{version}` | The request draft and the validated spec versions produced by Request Understanding |
| POST | `/api/v1/campaigns/{id}/approve` | Approve a spec version (`{"spec_version": 1}`); experiments start only after approval |
| POST | `/api/v1/campaigns/{id}/decline`, `/stop` | Decline the plan; stop a running campaign (the kill switch for one campaign) |
| GET | `/api/v1/campaigns/{id}/events?after=<seq>` | The event timeline; poll with the last `seq` seen |
| GET | `/api/v1/campaigns/{id}/planning`, `/experiments`, `/runs/{run_id}`, `/history` | Planning Agent proposals and critiques, experiments, one k6 run, and the history the planner reads |
| GET | `/api/v1/campaigns/{id}/evidence`, `/estimate`, `/feedback`, `/stop-decisions` | Processed evidence, the capacity estimate, the Result Analysis Agent's findings, and the stop decisions |
| GET | `/api/v1/campaigns/{id}/report` | The final report, once the campaign has ended |
| GET | `/api/v1/targets` | Approved targets |

### Example: a campaign on GKE

This is the campaign verified on the cluster on 2026-11-13 ([cloud-rollout-verification.md](cloud-rollout-verification.md)).

Create it. The body is [cloud-request.json](evidence/cloud-request.json):

```bash
curl -s -X POST localhost:3002/api/v1/campaigns -H 'content-type: application/json' -d @docs/ms3/evidence/cloud-request.json
```

```json
{
  "title": "Cloud Vertex E2E dee84b8",
  "intent": "Create exactly one performance characterization campaign for GET / at 10 requests per second. p95 SLO 300 ms, maximum error rate 1%. ...",
  "spec": {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local@sha256:29dbf276...", "port": 3333, "health_path": "/"}
  }
}
```

The response is the campaign (`"phase": "UNDERSTANDING"`). Poll it until Request Understanding has produced a spec and the phase is `AWAITING_APPROVAL`, then approve that version:

```bash
curl -s localhost:3002/api/v1/campaigns/<id>
curl -s -X POST localhost:3002/api/v1/campaigns/<id>/approve -H 'content-type: application/json' -d '{"spec_version": 1}'
curl -s "localhost:3002/api/v1/campaigns/<id>/events?after=0"
curl -s localhost:3002/api/v1/campaigns/<id>/report
```

After about two minutes the campaign is finished ([full record](evidence/cloud-campaign.json)):

```json
{
  "id": "a3bdc1ca-7d52-4bde-831f-5709f4ec72be",
  "status": "FINISHED",
  "phase": "DONE",
  "stop_reason": "OBJECTIVE_REACHED",
  "objective": "performance_characterization",
  "endpoint": "GET /",
  "headline": "at least 10 rps",
  "remaining_budget": {"cost_usd": 0.985, "experiments": 0, "runtime_seconds": 45}
}
```

The report holds the Result Analysis Agent's findings ([full report](evidence/cloud-report.json)):

```json
{
  "status": "FINISHED",
  "estimate": {"capacity": {"lower_rps": 10.0, "upper_rps": null, "valid_experiments": 1}},
  "findings": [
    "Experiment 175913d5-fcd3-464c-a87c-46d097780444 achieved 10.0 RPS with 0.0 error rate and a p95 latency of 0.97 ms, passing all evaluated SLOs.",
    "All 100 requests returned status code 200 successfully."
  ]
}
```

### Tests

| Tests | What they cover |
|---|---|
| `src/coordinator-service/tests/integration/` | Campaign flows through the API with the workflow running: create, clarify, approve, decline, stop, events, report, persistence in PostgreSQL and MongoDB |
| `src/coordinator-service/tests/unit/` | Workflow, stop rules, history, operations and the internal HTTP clients |
| `tests/contracts/` | The request, plan, execution and evidence contracts shared by the services |
| `src/agents-service/tests/`, `src/harness-service/tests/` | The internal agent and Harness APIs behind the Coordinator |

How to run them is in the [main README](../../README.md#tests).

## 2. Request-extraction prediction API

The prediction server is [`ml/request-extraction/extraction/serve.py`](../../ml/request-extraction/extraction/serve.py). It is a FastAPI app that follows the Vertex AI custom-container contract and is registered in the Model Registry as `atlas-request-extraction`, version 3. Vertex AI routes `:predict` calls on the endpoint to the container's `POST /predict` and checks `GET /health`. The endpoint is deployed when needed and removed afterwards; see [deploy and remove it](#deploy-and-remove-the-endpoint).

### Endpoints

| Method | Path | Response |
|---|---|---|
| GET | `/health` | `200 {"status": "ok", "device": "cuda"}` when the model is loaded; `503 {"status": "loading"}` while it loads; `500 {"status": "error", "error": "..."}` if loading failed |
| POST | `/predict` | `200` with one prediction per instance; `503 {"error": "model not loaded"}` before the model is ready |

### Input

```json
{
  "instances": [
    {"draft": {...}, "questions": ["..."], "message": "..."}
  ],
  "parameters": {"max_new_tokens": 384}
}
```

| Field | Meaning |
|---|---|
| `draft` | The request JSON so far: `target`, `specs` and optional `constraints`. `{}` on a first turn |
| `questions` | The follow-up questions the service asked in the previous turn, if any |
| `message` | The user's new message |
| `parameters.max_new_tokens` | Optional; default 384 |

Vertex AI sorts the keys of each instance before it reaches the container. The server restores the key order the model was trained on before it builds the prompt.

### Output

| Field | Meaning |
|---|---|
| `predictions[].spec` | The updated request JSON, or `null` if the model's output is not a JSON object |
| `predictions[].text` | The raw model output |
| `predictions[].valid_json` | Whether `text` parsed as one JSON object |
| `seconds` | Generation time, in the container's reply. Through the Vertex AI endpoint the caller receives `predictions` together with the deployed model's ID and version instead |

### Example

A follow-up turn sent to the deployed endpoint on 2026-11-11 ([deployment-evidence.md](deployment-evidence.md#12-programmatic-request-with-the-vertex-ai-sdk), [console screenshot](deployment-evidence.md#5-live-request-from-the-consoles-test-panel)):

```bash
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" -H 'content-type: application/json' \
  https://us-central1-aiplatform.googleapis.com/v1/projects/project-4ac7148a-da89-4827-87d/locations/us-central1/endpoints/<endpoint id>:predict \
  -d '{
    "instances": [{
      "draft": {
        "target": {"type": "endpoint", "url": "https://catalog.dev.local"},
        "specs": [{"objective": {"type": "performance_characterization"},
                   "slo": {"p95_latency_ms": 400},
                   "workload": {"method": "GET", "path": "/api/items", "target_rps": 1000}}]
      },
      "questions": [],
      "message": "also keep errors under 2%"
    }]
  }'
```

The prediction returned (`text`, which repeats the JSON as a string, is shortened). The model added `max_error_rate` and kept the rest of the draft:

```json
{
  "predictions": [
    {
      "spec": {
        "specs": [
          {
            "objective": {"type": "performance_characterization"},
            "slo": {"p95_latency_ms": 400.0, "max_error_rate": 0.02},
            "workload": {"path": "/api/items", "method": "GET", "target_rps": 1000.0}
          }
        ],
        "target": {"type": "endpoint", "url": "https://catalog.dev.local"}
      },
      "text": "...",
      "valid_json": true
    }
  ]
}
```

The same call from Python:

```python
from google.cloud import aiplatform

aiplatform.init(project="project-4ac7148a-da89-4827-87d", location="us-central1")
response = aiplatform.Endpoint("<endpoint id>").predict(instances=[{"draft": {}, "questions": [], "message": "GET /health at 50 rps"}])
print(response.predictions[0]["spec"])
```

`python -m extraction.endpoint_eval --endpoint <endpoint id>` sends all 250 test turns this way and logs the scores and latency to W&B ([results](finetuning-report.md#serving-from-a-vertex-ai-endpoint)).

### Run it locally

From `ml/request-extraction/`, with merged weights in a local folder or a `gs://` path:

```bash
AIP_STORAGE_URI=outputs/merged python -m extraction.serve        # listens on :8080
curl -s localhost:8080/health
curl -s -X POST localhost:8080/predict -H 'content-type: application/json' \
  -d '{"instances": [{"draft": {}, "questions": [], "message": "GET /api/items at 100 rps, p95 under 400 ms"}]}'
```

### Deploy and remove the endpoint

```bash
cd ml/request-extraction
python -m extraction.submit deploy --model 3245081575787855872@3     # one n1-standard-4 with a T4; prints the endpoint id
python -m extraction.submit undeploy --endpoint <endpoint id>         # removes the endpoint; the model stays in the registry
```

### Tests

| Test | What it covers |
|---|---|
| `tests/test_serve.py::test_prediction_reply_and_restored_draft_order` | The response format, and the training key order restored in the prompt |
| `tests/test_serve.py::test_health_answers_while_a_prediction_is_generating` | `/health` answers while a prediction is generating, so Vertex AI health checks do not time out |
| `tests/test_serve.py::test_concurrent_predictions_use_the_model_one_at_a_time` | Concurrent requests all succeed and use the model one at a time |
| `tests/test_serve.py::test_routes_report_a_model_that_is_not_loaded` | `503` from both routes before the model is loaded |
| `tests/test_extraction.py::test_serving_restores_the_key_order_vertex_sorts_away` | Key-order restoration on its own |

The tests replace generation with a stub, so they run without a GPU or model weights: `cd ml/request-extraction && .venv/bin/python -m pytest -q tests`.
