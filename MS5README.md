# MS5: deployment and final delivery

This is the submission index for **main**. It distinguishes implementation from live evidence and remaining team deliverables. It is not a claim that the submission is complete.

Requirements: https://harvard-iacs.github.io/2026-AC215/milestone5/ (checked December 12, 2026).

| Requirement | Implementation / evidence | Remaining action |
|---|---|---|
| Kubernetes application deployment | [Application deployment](infra/kubernetes/application/README.md); [successful main run](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47967097457) | Restore application-project billing and verify current availability |
| Manual scale up and down | [Bounded frontend demonstration](docs/ms5/scaling.md), with recorded commands and replica readiness | Run against GKE and commit actual logs; live access currently blocked |
| Unit tests across application containers | Backend, frontend, Docker and model-server suites in [CI](.github/workflows/ci.yml) | Inspect PR CI; ML tests added here use mocked generation, not GPU weights |
| Exposed API integration checks on every PR | Required real HTTP campaign plus frontend/coordinator integration | Already implemented |
| Deploy to Kubernetes after main CI | Existing main-only CD with schema/auth/campaign guards and verified recovery | New deployment needs billing; PR merge alone does not prove rollout |
| At least 70% backend/API line coverage and gaps | Explicit separate aggregate backend/API line gates; [baseline](docs/ms5/evidence/baseline.json); `backend-reports/coverage-gaps.md` lists functions/modules | Verify new PR artifacts; existing per-package 50% and overall combined 70% checks retained |
| Data preparation, training, evaluation | Vertex pipeline now validates/snapshots supplied splits or generates disjoint data; hashes the dataset | New GPU-backed run pending |
| Retraining on code/new data and validated deployment | [ML release workflow](.github/workflows/ml-retrain.yml); [setup and thresholds](docs/ms5/ml-release.md) | Configure separate ML identity/endpoint, enable workflow, collect a successful live release |
| Setup, deployment, usage, limitations | Root README and linked runbooks | Check links and demo environment before submission |
| Six-minute MP4 at least 720p | [Recording script and shot list](docs/ms5/video-script.md) | Team must record a real live demo and export MP4; no recording claimed |
| 600–800-word blog with visual | [Blog draft](docs/ms5/blog.md), architecture diagram | Review and publish/share the final link |
| Self/peer review forms | Personal team deliverable | Each member must complete truthfully; not filled by this PR |
| Showcase public URL and QR | [QR](docs/ms5/app-qr.svg), [public app](https://atlas-frontend-137413154615.europe-west1.run.app) | Verify public sign-in and a real campaign after billing restoration |

## Current blockers

On December 12, `gcloud container clusters get-credentials` returned a billing-disabled 403 for `atlas-513600`. No billing configuration was changed. The public homepage, `/api/healthz` and `/readyz` each returned HTTP 503 in the same check. The separate existing ML project has billing enabled but no endpoints were listed. The new ML workflow is intentionally inactive until its explicit configuration is supplied; a skipped workflow is not CT evidence.

The course requests a December 14 showcase and final submission by December 15, 10 PM ET. Submit the **main** repository link, actual MP4, blog link, and personal review forms through the course portal. A merged PR does not submit these deliverables.
