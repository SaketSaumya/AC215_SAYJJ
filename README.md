# SAYJJ: ATLAS, a Guarded Agentic AI Platform for Systems Experimentation

AC215 (Harvard) course project, Team SAYJJ. Users state what to investigate about an HTTP service and the constraints; ATLAS plans, runs and analyzes budget-constrained load-testing experiments to characterize performance, estimate SLO-limited capacity and diagnose bottlenecks. A deterministic Coordinator orchestrates four reasoning agents (request understanding, experiment planning, provisioning, result analysis) and a rule-enforced Harness that validates, deploys and executes every experiment using local Docker Compose or Kubernetes deployment and k6 execution backends.

**Milestone 5:** [Requirements, implementation, evidence and remaining submission tasks](MS5README.md).

**Contents:** [Milestone 4](#milestone-4) · [Milestone 3](#milestone-3) · [Run it locally](#run-it-locally) · [Code layout](#code-layout) · [Documentation](#documentation)

## Milestone 4

The [MS4 report](MS4README.md) covers application changes, local setup, tests and submission layout. The [application design](docs/ms4/application-design.md) connects interface mockups and user flows to the architecture, data flow, sequence diagram and API contracts.

MS4 adds multi-step journeys and AI-assisted flow drafting, expands target sources and endpoint administration, introduces Google sign-in, and adds automated build, lint and test checks. See the [local walkthrough](docs/ms4/local-walkthrough.md), [backend/API report](docs/ms4/backend-test-report.md), [real-service results](docs/ms4/user-flow-test-report.md), and [sign-in verification](docs/ms4/sign-in-verification.md).

**CI/CD (MS4 + MS5):** [Pipeline, existing tests, coverage, and GKE deployment setup](docs/ci-cd.md).
GitHub Actions validates every push and pull request. Main-branch deployment runs
after CI once the documented production identity and `CD_ENABLED` variable are configured.

**Website monitoring:** [Public uptime checks and email alerts](infra/monitoring/README.md) provides Cloud Shell setup for the homepage and public Coordinator readiness path.

## Milestone 3

Milestone 3 moves ATLAS onto Google Cloud and adds a fine-tuned model. All four services run on GKE (project `atlas-513600`). The agents call Gemini through Vertex AI, k6 runs as Kubernetes Jobs, and raw results go to Cloud Storage. Alongside this, a small open model for request extraction was fine-tuned on Vertex AI, tracked in Weights & Biases, wrapped in a Vertex AI pipeline and served from a Vertex AI endpoint.

The supporting documents and screenshots are in [`docs/ms3/`](docs/ms3/README.md).

### Changes since Milestone 2

| Area | What was added or changed | Where | PR |
|---|---|---|---|
| Fine-tuned model | LoRA fine-tune of Qwen2.5-1.5B-Instruct for request extraction, trained as a Vertex AI custom job and tracked in W&B; evaluated against the base model and the production Gemini prompt | [`ml/request-extraction/`](ml/request-extraction/README.md) | [#16](https://github.com/SaketSaumya/AC215_SAYJJ/pull/16) |
| ML pipeline | The data, training, evaluation, metric-check and merge steps as one Vertex AI (Kubeflow) pipeline | [`extraction/pipeline.py`](ml/request-extraction/extraction/pipeline.py) | [#16](https://github.com/SaketSaumya/AC215_SAYJJ/pull/16) |
| Model serving | Prediction server (FastAPI) in the Vertex AI custom-container contract; Model Registry entry and online endpoint | [`extraction/serve.py`](ml/request-extraction/extraction/serve.py), [`extraction/submit.py`](ml/request-extraction/extraction/submit.py) | [#16](https://github.com/SaketSaumya/AC215_SAYJJ/pull/16) |
| Agents on Vertex AI | All four agents call Gemini through Vertex AI with Workload Identity instead of an API key | [`docs/ms3/vertex-ai.md`](docs/ms3/vertex-ai.md) | [#11](https://github.com/SaketSaumya/AC215_SAYJJ/pull/11) |
| Kubernetes provisioning | The Harness deploys the service under test into namespace `atlas-targets` with scoped RBAC, recovery and cleanup | [`docs/ms3/kubernetes-provisioning.md`](docs/ms3/kubernetes-provisioning.md) | [#10](https://github.com/SaketSaumya/AC215_SAYJJ/pull/10) |
| k6 on Kubernetes | The Executor runs k6 as Kubernetes Jobs that upload their raw output to Cloud Storage | [`executor/k6/README.md`](src/harness-service/atlas_harness/executor/k6/README.md) | [#9](https://github.com/SaketSaumya/AC215_SAYJJ/pull/9) |
| Databases and storage | PostgreSQL and MongoDB on GKE with persistent disks; the artifact bucket and its workload identities | [`infra/kubernetes/databases/`](infra/kubernetes/databases/README.md), [`infra/kubernetes/artifacts/`](infra/kubernetes/artifacts/README.md) | [#12](https://github.com/SaketSaumya/AC215_SAYJJ/pull/12) |
| Result processing | The Result Processor retrieves raw k6 metrics from Cloud Storage; run records and evidence keep the `gs://` references | [`docs/ms3/metrics-and-results.md`](docs/ms3/metrics-and-results.md) | [#16](https://github.com/SaketSaumya/AC215_SAYJJ/pull/16) |
| Cloud rollout | Build and rollout configuration for the four services, and a campaign verified end to end on GKE | [`infra/kubernetes/application/`](infra/kubernetes/application/README.md), [`docs/ms3/cloud-rollout-verification.md`](docs/ms3/cloud-rollout-verification.md) | [#13](https://github.com/SaketSaumya/AC215_SAYJJ/pull/13) |
| Monitoring | Cloud Logging queries for every service, a log-collection check and saved evidence | [`docs/ms3/logging.md`](docs/ms3/logging.md), [`scripts/cloud_logs.py`](scripts/cloud_logs.py) | [#14](https://github.com/SaketSaumya/AC215_SAYJJ/pull/14) |
| Budget forecasting | The rule-based planner forecasts the remaining experiments and their cost, adds the forecast to each proposal, and stops before the first run when the budget cannot cover even the best case | [`docs/design/lld/budget-forecast.md`](docs/design/lld/budget-forecast.md) | [#15](https://github.com/SaketSaumya/AC215_SAYJJ/pull/15) |

Local Docker Compose remains the default way to run ATLAS on one machine; the Kubernetes backends are selected by configuration.

### Reproduce the training run

The training run is Vertex AI custom job `2521717076352040960` (one NVIDIA T4, `us-central1`), logged as W&B run [`4v8n6qs1`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/4v8n6qs1). The results and the comparison with Gemini are in the [fine-tuning report](docs/ms3/finetuning-report.md) and the [W&B report](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/reports/Request-extraction-LoRA-fine-tune-of-Qwen2-5-1-5B-against-the-Gemini-baseline--VmlldzoxODI5NTU0NA?accessToken=z8x4o6ks3yioalo83mec8u25oqz07js3cvp5n1x1xpvxk4fzt7wk1iw0bbcrdk9n) (view-only link, no W&B account needed; the project's run pages are visible to team members only).

- **Experiment tracking:** Weights & Biases, project `atlas-request-extraction`. Entity, project and tags are set in [`configs/qwen2.5-1.5b-lora.yaml`](ml/request-extraction/configs/qwen2.5-1.5b-lora.yaml). The job reads the W&B API key from Secret Manager.
- **Vertex AI job configuration:** project, region, bucket, image registry, service account and machine types are in [`configs/gcp.yaml`](ml/request-extraction/configs/gcp.yaml). The hyperparameters (LoRA rank 16, 3 epochs, learning rate 2e-4, seed 7) are in the training config above.

From `ml/request-extraction/`, with `gcloud` signed in and `WANDB_API_KEY` in `../../../secrets/atlas.env` (a `secrets` folder next to the repository, never inside it):

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-train.txt -r requirements-serve.txt google-cloud-aiplatform kfp
bash scripts/setup_gcp.sh                     # once: APIs, bucket, registry, service account, W&B key in Secret Manager
.venv/bin/python -m extraction.generate --out data --seed 7
.venv/bin/python -m extraction.submit build             # training and serving image, built by Cloud Build
.venv/bin/python -m extraction.submit upload-data
.venv/bin/python -m extraction.submit train --config configs/qwen2.5-1.5b-lora.yaml --machine t4
```

The job prints its console link. The run appears in W&B as soon as training starts, and the test metrics are logged when it ends.

### Run the ML pipeline

A complete run, [`atlas-request-extraction-20261115185456`](https://console.cloud.google.com/vertex-ai/locations/us-central1/pipelines/runs/atlas-request-extraction-20261115185456?project=project-4ac7148a-da89-4827-87d), succeeded on Vertex AI Pipelines on 2026-11-15 and reproduced the separately submitted training job; the results are in [docs/ms3/pipeline.md](docs/ms3/pipeline.md#recorded-run).

The pipeline runs the same steps as one Vertex AI pipeline: generate the dataset, train and evaluate on a T4, check the test metrics against fixed limits, and merge the adapter only if the check passes. Definition: [`extraction/pipeline.py`](ml/request-extraction/extraction/pipeline.py). Compiled spec: [`pipeline.yaml`](ml/request-extraction/pipeline.yaml). Details: [docs/ms3/pipeline.md](docs/ms3/pipeline.md).

```bash
cd ml/request-extraction
.venv/bin/python -m extraction.pipeline compile         # writes pipeline.yaml, starts nothing
.venv/bin/python -m extraction.pipeline run             # submits one run to Vertex AI Pipelines
.venv/bin/python -m extraction.pipeline run --param run_name=my-run --param min_field_f1=0.97
```

### Deploy the services

**ATLAS on GKE.** Cluster `atlas-dev-cluster` (`us-east1`), namespace `atlas`. Cloud Build builds the four images from a commit ([`cloudbuild.json`](infra/kubernetes/application/cloudbuild.json)). The rollout applies each image digest together with its patch, which sets the Kubernetes backends, the artifact bucket and the workload identities. The full procedure, its checks and rollback are in [infra/kubernetes/application/README.md](infra/kubernetes/application/README.md).

```bash
# Build the four images from the tracked source of one commit
git archive --format=tar.gz -o /tmp/atlas-src.tar.gz HEAD src shared .dockerignore
gcloud builds submit /tmp/atlas-src.tar.gz --project atlas-513600 \
  --config infra/kubernetes/application/cloudbuild.json --substitutions _SOURCE_SHA=$(git rev-parse --short HEAD)
# Identities, permissions and the Harness volume the patched Deployments rely on
kubectl apply -f infra/kubernetes/artifacts/service-account.yaml -f infra/kubernetes/harness/executor-rbac.yaml \
  -f infra/kubernetes/provisioning/target-rbac.yaml -f infra/kubernetes/application/harness-runtime.yaml \
  -f infra/kubernetes/vertex/service-account.yaml
```

Each Deployment (`atlas-coordinator`, `atlas-agents`, `atlas-harness`, `atlas-frontend`) is then updated once with its new image digest and its patch (`coordinator-patch.yaml`, `vertex/agents-patch.yaml`, `harness-patch.yaml`). The images currently running are listed in [cloud-images.json](docs/ms3/evidence/cloud-images.json). The databases and their Secrets are set up once, following [infra/kubernetes/databases/README.md](infra/kubernetes/databases/README.md).

**Fine-tuned model on Vertex AI.** The merged model is registered in the Model Registry (`atlas-request-extraction`, version 3) and served from an online endpoint on one T4. The endpoint is removed when it is not in use, because the GPU node bills by the hour. To bring it back and remove it again:

```bash
cd ml/request-extraction
.venv/bin/python -m extraction.submit deploy --model 3245081575787855872@3   # prints the endpoint id, takes 10 to 30 minutes
.venv/bin/python -m extraction.submit undeploy --endpoint <endpoint id>
```

Console screenshots of the training job, registry, endpoint, requests, GPU metrics and logs are in [docs/ms3/deployment-evidence.md](docs/ms3/deployment-evidence.md).

### Access the API

Two APIs are documented in [docs/ms3/api.md](docs/ms3/api.md), with their endpoints, input and output formats, example calls and tests.

**ATLAS REST API** (Coordinator, `/api/v1`), the only entry point for the UI and scripts. On GKE it is reached through the frontend's proxy:

**Public access for teaching staff:** [open ATLAS](https://atlas-frontend-137413154615.europe-west1.run.app/), [interactive API docs](https://atlas-frontend-137413154615.europe-west1.run.app/docs), [OpenAPI schema](https://atlas-frontend-137413154615.europe-west1.run.app/openapi.json). No GCP account or port-forward is required. Choose **Sign in with Google** with a Harvard or Brown Google account. Campaigns are private to their owner, so a new account starts with an empty list; the earlier demonstration runs are recorded in [docs/ms3/public-access-verification.md](docs/ms3/public-access-verification.md) and the sign-in rollout in [docs/ms4/sign-in-verification.md](docs/ms4/sign-in-verification.md). [Cloud Run deployment and bounded end-to-end verification](infra/cloud-run/README.md) describe the public gateway and current supported workflow (fixed-RPS characterization; capacity search remains unsupported by the Gemini planner).

The API needs a signed-in session for everything except `/readyz`, `/api/v1/auth/*` and the documentation. A browser session works directly. A script signs in with a Google ID token, as `scripts/smoke_public.py` does for the `atlas-smoke` service account (team members holding the Token Creator role on it):

```bash
curl -s https://atlas-frontend-137413154615.europe-west1.run.app/readyz
ATLAS_SMOKE_ID_TOKEN=$(gcloud auth print-identity-token \
    --impersonate-service-account=atlas-smoke@atlas-513600.iam.gserviceaccount.com \
    --audiences=137413154615-7807oju6didm9jaf6j3dduh699pv2ks3.apps.googleusercontent.com --include-email) \
python3 scripts/smoke_public.py --base https://atlas-frontend-137413154615.europe-west1.run.app --output /tmp/atlas-public-smoke
```

**Request-extraction prediction API** (`POST /predict`, `GET /health`) on the Vertex AI endpoint:

```bash
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" -H 'content-type: application/json' \
  https://us-central1-aiplatform.googleapis.com/v1/projects/project-4ac7148a-da89-4827-87d/locations/us-central1/endpoints/<endpoint id>:predict \
  -d '{"instances": [{"draft": {"target": {"type": "endpoint", "url": "https://catalog.dev.local"}, "specs": []}, "questions": [], "message": "GET /api/items at 100 rps, p95 under 400 ms"}]}'
```

### Monitoring

The services write to stdout and stderr; GKE's logging agent collects these into Cloud Logging. [`scripts/cloud_logs.py`](scripts/cloud_logs.py) queries one service, a campaign or the errors, and checks that collection works. What is monitored and how to reach the logs: [docs/ms3/logging.md](docs/ms3/logging.md). The model endpoint's traffic, response codes, GPU use and request logs are in Cloud Monitoring and Cloud Logging, as shown in [deployment-evidence.md](docs/ms3/deployment-evidence.md#6-endpoint-traffic-and-response-codes). Campaign progress itself is recorded as events in PostgreSQL and served by `GET /api/v1/campaigns/<id>/events`.

### Evidence of a running system

The training run tracked in W&B (run `4v8n6qs1`):

![W&B run page: training loss, token accuracy, learning rate and gradient norm](docs/ms3/images/wandb-01-training-run-charts.jpg)

The deployed model answering a request from the Vertex AI console:

![Vertex AI console test panel with a JSON request and the model's JSON response](docs/ms3/images/gcp-05-console-test-request.jpg)

The public ATLAS API on Cloud Run answering a `curl` request:

![Public API curl response showing the completed campaign report](docs/ms3/images/cloud-run-public-api-curl.png)

More evidence:

| Evidence | Page |
|---|---|
| W&B run overview, project runs and the published W&B report | [finetuning-report.md](docs/ms3/finetuning-report.md) |
| Vertex AI training job, Model Registry, endpoint, traffic, GPU metrics, logs and an SDK request | [deployment-evidence.md](docs/ms3/deployment-evidence.md) |
| A campaign run end to end on GKE: request, events, report, GCS artifacts, restart check | [cloud-rollout-verification.md](docs/ms3/cloud-rollout-verification.md) |
| Cloud Logging samples for the three backend services and the collection check | [logging.md](docs/ms3/logging.md#verified-run) |
| Cloud deployment and operations: public access, rebuild and redeploy, logs, and database, GCS and end-to-end evidence | [MS3README.md](MS3README.md) |

### Tests

To run the backend and API test suite with coverage from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-backend-test.txt
bash scripts/test_backend.sh
```

GitHub Actions runs the same command and uploads the coverage and test reports. For the test strategy, measured coverage, and optional database and Docker checks, see the [MS4 backend test report](docs/ms4/backend-test-report.md).

To run the frontend tests from `src/frontend` (Node 22):

```bash
npm ci
npm run test:coverage      # unit, component and screen tests; fails below 50% coverage
npm run test:integration   # the frontend's API modules against a real coordinator (needs uv)
ATLAS_PROVISIONING=template bash ../../scripts/start_local.sh   # the whole app in Docker Compose (template: no Gemini key needed)
npx playwright install chromium && npm run test:e2e             # browser tests against it
```

GitHub Actions runs all three (`.github/workflows/frontend-tests.yml`, called from `ci.yml`); a failure blocks the deployment. See the [MS4 frontend test report](docs/ms4/frontend-test-report.md).

The [MS4 CI/CD verification record](docs/ms4/ci-cd-verification.md) traces PR #32 from approval and merge through automated tests, coverage, Cloud Build and a verified GKE rollout, with archived evidence. The [cicd test run evidence folder](cicd%20test%20run%20evidence/README.md) contains the full report, original ZIP and all extracted evidence files.

Other Python suites:

```bash
(cd ml/request-extraction && .venv/bin/python -m pytest -q tests)
python3 -m unittest discover -s scripts/tests -p 'test_cloud_logs.py'
```

[The user manual](docs/user-manual.md#10-running-the-checks) lists the frontend tests and the end-to-end smoke test.

## Run it locally

```bash
ATLAS_REQUEST_UNDERSTANDING=rules ATLAS_PLANNING=rules \
ATLAS_PROVISIONING=template ATLAS_ANALYSIS=rules ATLAS_STUB_SERVICES= \
./scripts/start_local.sh     # from the repository root → http://localhost:3000
```

One command starts all seven containers: the frontend, the coordinator, agents-service, harness-service, PostgreSQL, MongoDB and a one-shot migration. Campaigns run real load tests: the harness deploys the service under test and runs k6 against it through the host's Docker Engine. [docs/user-manual.md](docs/user-manual.md) explains what each service and container does, how to use the app and the API, and how to run the checks.

## Code layout

Four application containers, one folder each ([layout guide](docs/design/code-structure.md)): `src/frontend/`, `src/coordinator-service/`, `src/agents-service/` and `src/harness-service/`, each with its own README, Dockerfile and tests. Shared contracts, persistence and artifact helpers live under `shared/`.

| Folder | Contents |
|---|---|
| `src/` | The four application services |
| `shared/` | Contracts, persistence and storage helpers used by the services |
| `ml/request-extraction/` | The fine-tuned request-extraction model: data, training, evaluation, pipeline and serving ([README](ml/request-extraction/README.md)) |
| `infra/compose/` | The local Docker Compose stack |
| `infra/kubernetes/` | GKE configuration: application rollout, databases, artifact storage, RBAC, Vertex AI identity, logging check |
| `scripts/` | Local start, demo and smoke-test scripts, and the Cloud Logging helper |
| `tests/` | Contract tests shared across services |
| `docs/` | Architecture, design, user manual and milestone documents |

Component guides: [Policy Validator](src/harness-service/atlas_harness/policy_validator/README.md), [Result Processor](src/harness-service/atlas_harness/result_processor/README.md), [k6 Executor](src/harness-service/atlas_harness/executor/k6/README.md) and [Result Analysis Agent](src/agents-service/atlas_agents/analysis/README.md). Analysis defaults to rules mode; its guide explains how to enable Gemini and check feedback.

## Documentation

- [`MS4README.md`](MS4README.md) and [`docs/ms4/`](docs/ms4/README.md): current application design, local walkthrough and MS4 verification reports.
- [`docs/ms3/`](docs/ms3/README.md): Milestone 3 documents and evidence.
- [`docs/architecture.md`](docs/architecture.md): agreed system architecture, request contract, components, rules and Milestone 2 job split.
- [`docs/design/`](docs/design/README.md): detailed design for developers: workflow, decisions, code structure, contracts, database, REST API, Coordinator and kill switch, execution, agents and RAG, data flow, user flows, development guide and the low-level design template.
- [`docs/user-manual.md`](docs/user-manual.md): running ATLAS locally, using the app and the API, and running the checks.
- [`docs/datasets.md`](docs/datasets.md): data sources, storage and draft evidence fields.
- [`docs/reference/ATLAS_Complete_Workflow.pdf`](docs/reference/ATLAS_Complete_Workflow.pdf): the team's decided end-to-end campaign workflow (rendered as Markdown in `docs/design/workflow.md`).
- [`docs/reviews/`](docs/reviews/): review records of merged pull requests.
- `latex/sow.tex` and `latex/proposal.tex` build the Milestone 1 Statement of Work and the full project proposal (`cd latex && latexmk -pdf proposal.tex sow.tex`). Shared style and team block: `latex/preamble.tex`, `latex/meta.tex`; figures in `latex/figures/`.

## Pulumi infrastructure

[Pulumi foundation and ownership guide](infra/pulumi/README.md) provides read-only references to the existing GCP resources and a separate create mode for an isolated GKE/VPC/NAT/registry/artifact-bucket stack. Infrastructure code is tested in a credential-free PR workflow. Application deployment remains in the existing CI/CD workflow; existing production resources have not been imported or recreated by Pulumi.
