# ATLAS — guarded experiments for HTTP services

ATLAS helps a user describe an HTTP workload, approve a bounded experiment, run it with k6, and inspect measured latency, errors and throughput. Team SAYJJ's AC215 project includes Google sign-in, private campaigns, multi-step user journeys, container/Git targets, and evidence-backed reports.

**[Open the application](https://atlas-frontend-137413154615.europe-west1.run.app)** · **[Presentation](https://saketsaumya.github.io/AC215_SAYJJ/)** · **[User manual](docs/user-manual.md)** · **[MS5 deliverables](MS5README.md)** · **[Architecture](docs/architecture.md)**

Teaching staff can sign in with a Harvard or Brown Google account. Campaigns belong to their owner; a new account initially has no campaigns. Public [API documentation](https://atlas-frontend-137413154615.europe-west1.run.app/docs) and [readiness](https://atlas-frontend-137413154615.europe-west1.run.app/readyz) are available without a GCP account. [QR code](docs/ms5/app-qr.svg).

## MS5 evidence and deliverables

Requirements: [AC215 Milestone 5](https://harvard-iacs.github.io/2026-AC215/milestone5/). Submit the **main** repository, not a feature branch. Evidence is dated and tied to its source; historical runs are not presented as tests of later commits.

| Requirement | Code and evidence |
|---|---|
| Kubernetes deployment and manual scaling | Four ready application Deployments; **frontend 1 → 2 → 1 ready replicas**, verified December 14 UTC. [Exact commands/readiness log](docs/ms5/evidence/scaling-20261214/scaling.jsonl), [recovery record](docs/ms5/evidence/scaling-20261214/recovery.json), commands below |
| PR tests and exposed API integration | [CI](.github/workflows/ci.yml) runs backend, frontend, model contract, container and real HTTP campaign checks; [pipeline guide](docs/ci-cd.md) |
| At least 70% backend/API line coverage | Separate backend and API line gates; [measured main-run coverage](docs/ms5/evidence/main-release-20261214/line-coverage-gates.json): **93.77% backend, 95.85% API**. Each run uploads fresh coverage and an uncovered-functions report |
| Deploy after main CI | [Deployment workflow](.github/workflows/deploy.yml), image digests, schema/auth checks, rollout checks, diagnostics and verified recovery; includes the public Cloud Run frontend |
| ML preprocessing/training/evaluation and automatic release | [Vertex pipeline](ml/request-extraction/extraction/pipeline.py), [release workflow](.github/workflows/ml-retrain.yml), [thresholds and activation prerequisites](docs/ms5/ml-release.md). **New release automation is not yet enabled/live-verified** |
| Infrastructure as code | [Pulumi](infra/pulumi/README.md), reference existing resources or create an isolated foundation; validation workflow. Existing production resources were not imported into Pulumi management |
| Practical feasibility sample | [Public-project catalog, method and real campaign results](docs/ms5/feasibility.md) |
| Blog, video, showcase | [Blog draft](docs/ms5/blog.md), [six-minute recording script](docs/ms5/video-script.md), [QR](docs/ms5/app-qr.svg). Actual MP4, published blog link and personal forms remain team submission tasks |

The public homepage, `/api/healthz` and `/readyz` passed [fresh checks](docs/ms5/evidence/public-health-20261214.json). Billing had blocked a December 12 deployment; access was restored before these checks. See [the submission index](MS5README.md) for current release verification and remaining work.

[Final submission audit](docs/ms5/submission-audit.md) records the current-main checks, remaining deliverables and repository cleanup.

## Run locally

Prerequisites: Git, Docker Engine/Desktop with Compose **2.24.4 or newer**, and enough memory for the application, two databases, a target and k6 (8 GB allocated to Docker is a practical starting point). Python **3.12** is used by CI and the scripts; Node **22** is needed for frontend development. The default ports are 3000, 9000, 9100, 9200, 15432 and 27017.

```bash
git clone https://github.com/SaketSaumya/AC215_SAYJJ.git
cd AC215_SAYJJ
ATLAS_REQUEST_UNDERSTANDING=rules ATLAS_PLANNING=rules \
ATLAS_PROVISIONING=template ATLAS_ANALYSIS=rules ATLAS_STUB_SERVICES= \
./scripts/start_local.sh
```

Open `http://localhost:3000`. This runs real services and k6 using deterministic rules/template agents, without model credentials. The local frontend uses development authentication; production uses Google sign-in. Local database passwords are development defaults. The Harness needs the Docker socket to launch isolated targets and load generators.

For Gemini configuration and cloud credentials, follow the [agents guide](src/agents-service/README.md) and [Vertex setup](docs/ms3/vertex-ai.md). Keep credentials outside Git. Stop the local stack with:

```bash
docker compose -f infra/compose/docker-compose.yml down
```

### Use the application

1. Create a campaign and select an image, supported Git source, uploaded image, or authorized endpoint.
2. Describe the workload, latency/error targets and explicit budget. For a first trial, use QuickPizza, `GET /`, 10 requests/second and one short experiment.
3. Answer clarification questions, inspect the resolved specification, and approve it.
4. Follow provisioning/execution progress. Open the report for measured metrics, evidence quality and findings.
5. For a user journey, define ordered requests, assertions and extracted values; trial the sequence before increasing load. The [manual](docs/user-manual.md) includes examples and stop/cleanup behavior.

Do not load-test public demo hosts. Our feasibility sample deploys local copies of public open-source projects. The [reproducible evaluation](docs/ms5/feasibility.md) uses a separate Compose project and ports, so it does not replace an existing local ATLAS instance.

## Test and inspect coverage

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-backend-test.txt
bash scripts/test_backend.sh
```

Backend suites cover shared contracts/persistence, Coordinator HTTP/auth/ownership/workflows, agents, Harness validation/provisioning/k6/result processing, and release scripts. `pytest-cov`/coverage.py generate line and branch reports. CI separately requires at least **70% backend lines and 70% API lines**; other existing package/combined gates also apply. Download `backend-reports` from the relevant GitHub Actions run for `coverage-gaps.md` with uncovered modules/functions and coverage XML/HTML. [Main-run uncovered-functions report](docs/ms5/evidence/main-release-20261214/coverage-gaps.md), [test strategy](docs/ms4/backend-test-report.md).

```bash
cd src/frontend
npm ci
npm run lint
npm run build
npm run test:coverage
npm run test:integration       # requires uv; starts a real Coordinator
npx playwright install chromium
npm run test:e2e               # requires the local stack on port 3000
```

Frontend checks include Vitest unit/component tests, integration against the Coordinator, and Playwright browser journeys. The container CI job builds all four application images, exercises container contracts, and runs a real HTTP campaign against the connected services. The model CI suite uses mocked generation to check serving/training/release contracts; it does not run a GPU training job. See [frontend testing](docs/ms4/frontend-test-report.md), [model testing](ml/request-extraction/README.md) and [CI configuration](.github/workflows/ci.yml).

## CI/CD and cloud deployment

```mermaid
flowchart LR
    PR[Push / pull request] --> Checks[Lint + tests + coverage + builds]
    Checks --> Gate[CI passed]
    Gate --> Main{main branch?}
    Main -->|yes| Build[Cloud Build: immutable images]
    Build --> Preflight[Auth + schema + active-campaign checks]
    Preflight --> GKE[GKE rollout + readiness]
    GKE --> Public[Cloud Run frontend + public version checks]
    GKE -->|failure| Recovery[Diagnostics + restore previous images + verify]
    Public -->|failure| Recovery
```

GitHub OIDC authenticates the dedicated deployer without a stored service-account key. CI gates deployment; PR branches do not deploy production. Transient external operations have bounded retries; failures preserve diagnostics. Rollback checks recovery rather than treating an attempted restore as success. [Full pipeline and recovery guide](docs/ci-cd.md), [verified identity/configuration](docs/ci-cd-setup.md), [Cloud Run deployment](infra/cloud-run/README.md).

The application project is `atlas-513600`, cluster `atlas-dev-cluster` in `us-east1`, namespace `atlas`. The public frontend is in Cloud Run `europe-west1`. For a new installation, follow the [GKE application runbook](infra/kubernetes/application/README.md), including database, storage and workload identities, then [configure CI/CD](docs/ci-cd-setup.md). [Pulumi instructions](infra/pulumi/README.md) describe its supported scope and preview/apply steps.

### Kubernetes testing and manual scaling — exact procedure

The live demonstration on December 14 UTC completed in approximately 14 seconds. Frontend readiness was **1/1 before, 2/2 after scale-up, and 1/1 after restoration**. [Timestamped command log](docs/ms5/evidence/scaling-20261214/scaling.jsonl) includes actual resource-version preconditions and observed generation/replica counts.

```bash
export KUBECONFIG=/tmp/atlas-ms5-kubeconfig
gcloud container clusters get-credentials atlas-dev-cluster \
  --region us-east1 --project atlas-513600
kubectl --context gke_atlas-513600_us-east1_atlas-dev-cluster \
  -n atlas get deployments,hpa
# Read-only plan, followed by a bounded scale-up and automatic restoration.
python3.12 scripts/ci/scaling_demo.py \
  --context gke_atlas-513600_us-east1_atlas-dev-cluster --output reports/scaling-plan
python3.12 scripts/ci/scaling_demo.py \
  --context gke_atlas-513600_us-east1_atlas-dev-cluster --output reports/scaling-live --apply
```

The script uses `kubectl scale deployment/atlas-frontend --current-replicas=1 --replicas=2 --resource-version=...`, waits until all two replicas are ready/available/updated, then scales back with `--current-replicas=2 --replicas=1` and verifies readiness. It refuses an HPA-controlled or unsettled Deployment and saves the original count before mutation. Run in a quiet window without concurrent deployment. **Do not scale the Harness:** it owns a persistent execution registry. This demonstrates replica scaling, not improved full-system throughput. [Recovery instructions and detailed evidence](docs/ms5/scaling.md).

For public and authenticated campaign verification, use [the smoke-test runbook](infra/cloud-run/README.md). [Cloud Logging](docs/ms3/logging.md) and [uptime/alerting](infra/monitoring/README.md) cover operations separately from release checks.

## Model pipeline and limitations

The [request-extraction model](ml/request-extraction/README.md) is a Qwen2.5-1.5B LoRA fine-tune. The Vertex pipeline validates or generates disjoint data splits, records dataset hashes, trains, evaluates, gates quality and merges accepted weights. [Historical real training/pipeline evidence](docs/ms3/pipeline.md) and [fine-tuning results](docs/ms3/finetuning-report.md) are retained.

MS5 adds code/data-config triggers and guarded model promotion/recovery. The separate ML identity and endpoint must be configured before enabling `ML_RELEASE_ENABLED`; a new successful GPU-backed release remains unverified. Follow [ML release setup](docs/ms5/ml-release.md). The default application's Gemini agents remain separate from this endpoint.

Other boundaries: the sample evaluation is small and uses deterministic agents; it does not measure AI extraction accuracy or arbitrary-repository compatibility. Git builds require a suitable top-level Dockerfile in the local backend. Cloud target support is narrower. Gemini's public workflow supports fixed-RPS characterization; capacity search has documented limitations. Rollback cannot undo arbitrary database migrations. No claim of full high availability follows from the frontend scaling demonstration.

## Repository guide

| Path | Purpose |
|---|---|
| `src/` | Four services, their Dockerfiles, tests and component documentation |
| `shared/` | Installed contracts and persistence libraries; artifact I/O lives in the Harness |
| `infra/` | Compose, GKE, Cloud Run, monitoring and Pulumi |
| `ml/request-extraction/` | Dataset, training, evaluation, serving and model release |
| `scripts/` | Local startup, smoke tests, release checks and reproducible evidence tools |
| `docs/ms5/` | Final deliverables and dated evidence |
| `docs/ms3/`, `docs/ms4/` | Historical measured results and operational guides |

The submission tree excludes obsolete planning decisions, internal PR reviews, proposal sources, unused storage/contract scaffolds and duplicate generated coverage bundles. Runtime agent prompts, RAG corpus, tests and operational documentation remain part of the application. Earlier milestone reports may link to immutable historical files for provenance. [MS3 report](MS3README.md) · [MS4 report](MS4README.md).
