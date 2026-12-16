# MS5: deployment and final delivery

This is the submission index for **main**. It distinguishes implementation from live evidence and remaining team deliverables. It is not a claim that the submission is complete.

Requirements: https://harvard-iacs.github.io/2026-AC215/milestone5/ (rechecked 2026-12-15 ET). See the [final submission audit](docs/ms5/submission-audit.md) for the latest main-run status and cleanup findings.

| Requirement | Implementation / evidence | Remaining action |
|---|---|---|
| Kubernetes application deployment | [Application deployment](infra/kubernetes/application/README.md); [successful main run](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47967097457) | [Fresh public health](docs/ms5/evidence/public-health-20261214.json); main release verified below |
| Manual scale up and down | [Bounded frontend demonstration](docs/ms5/scaling.md), with recorded commands and replica readiness | **Passed 1 → 2 → 1 ready replicas**, [exact logs](docs/ms5/evidence/scaling-20261214/scaling.jsonl) |
| Unit tests across application containers | Backend, frontend, Docker and model-server suites in [CI](.github/workflows/ci.yml) | Inspect PR CI; ML tests added here use mocked generation, not GPU weights |
| Exposed API integration checks on every PR | Required real HTTP campaign plus frontend/coordinator integration | Already implemented |
| Deploy to Kubernetes after main CI | Existing main-only CD with schema/auth/campaign guards and verified recovery | [Main CI/CD succeeded, attempt 2](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/49022205190/attempts/2) |
| At least 70% backend/API line coverage and gaps | Explicit separate aggregate backend/API line gates; [baseline](docs/ms5/evidence/baseline.json); `backend-reports/coverage-gaps.md` lists functions/modules | Latest main: 93.77% backend / 95.85% API lines; uncovered functions/modules are in that run’s backend-reports artifact |
| Data preparation, training, evaluation | Vertex pipeline now validates/snapshots supplied splits or generates disjoint data; hashes the dataset | New GPU-backed run pending |
| Retraining on code/new data and validated deployment | [ML release workflow](.github/workflows/ml-retrain.yml); [setup and thresholds](docs/ms5/ml-release.md) | Configure separate ML identity/endpoint, enable workflow, collect a successful live release |
| Setup, deployment, usage, limitations | Root README and linked runbooks | Check links and demo environment before submission |
| Six-minute MP4 at least 720p | [Recording script and shot list](docs/ms5/video-script.md) | Team must record a real live demo and export MP4; no recording claimed |
| 600–800-word blog with visual | [Blog draft](docs/ms5/blog.md), architecture diagram | Review and publish/share the final link |
| Self/peer review forms | Personal team deliverable | Each member must complete truthfully; not filled by this PR |
| Showcase public URL and QR | [QR](docs/ms5/app-qr.svg), [public app](https://atlas-frontend-137413154615.europe-west1.run.app) | Public health and automated signed-in deployment checks passed; record the presentation demo |

## Current evidence and remaining work

Latest checked main commit: `016d30b`. [Run 49643202113](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/49643202113) passed all test/build/coverage jobs (93.77% backend and 95.85% API lines); deployment stopped before mutation because campaigns were active. The older successful release below remains historical evidence. Current public health was good; a successful deployment of `016d30b` is not claimed. The expanded evaluations and corrections in PRs #46/#47 are still awaiting merge.


Application billing was restored by the December 14 UTC checks. All four GKE application Deployments were ready. The frontend scaled from one to two ready replicas and back to one, and main CI/CD run **49022205190 attempt 2** succeeded for commit `7ef3dfc680791f09939329a1173a75af7738ef33`. [Workflow metadata and deployment records](docs/ms5/evidence/main-release-20261214/), [public health](docs/ms5/evidence/public-health-20261214.json). The December 12 billing-disabled record remains as historical evidence.

[The feasibility sample](docs/ms5/feasibility.md) completes three real local campaigns against public open-source projects, with reproducible commands and measured evidence. It is not a general AI accuracy claim.

The ML release variables remain unset, and the new automatic training/promotion workflow remains inactive. Its code and CPU tests are present; dedicated identity/endpoint setup and a successful live release are still required. The existing historical Vertex training run does not prove the new release workflow. Actual video recording, blog publication and individual forms are also outstanding; these are not represented as completed by repository changes.

The course requests a December 14 showcase and final submission by December 15, 10 PM ET. Submit the **main** repository link, actual MP4, blog link, and personal review forms through the course portal. A merged PR does not submit these deliverables.
