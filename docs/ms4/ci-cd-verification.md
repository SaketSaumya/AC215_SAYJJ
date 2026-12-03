# MS4 CI/CD verification — PR #32

**Result: merge, CI and GKE deployment succeeded.** The workflow executed **1,001 tests** (974 backend, 17 frontend and 10 Docker), with zero failures, errors or skips in these executed suites. The HTTP smoke campaign also passed. Backend coverage was **91.40% for lines + branches** and **93.75% for lines**. All four GKE Deployments run the successful build's exact image digests and have ready replicas.

Evidence captured on **December 3, 2026**.

## Traceability

| Item | Recorded value |
| --- | --- |
| PR | [#32 — frontend notebook redesign](https://github.com/SaketSaumya/AC215_SAYJJ/pull/32) |
| Reviewed PR head | `9d97fe1a018c56d2bd076ab85a1f47b8521bfd42` |
| Tested and deployed main commit | `1a6171f907e605ccc9918d9aae52b86aa3e15c97` |
| Merge time | December 3, 2026, **4:11:35 PM America/New_York** / 21:11:35 UTC |
| Pre-merge CI | [Successful PR run](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47200796557) |
| Main CI/CD | [Run 47203991886, attempt 1](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886) |
| Main workflow window | 21:11:39–21:19:14 UTC (4:11:39–4:19:14 PM ET) |
| Cloud Build | `078fe15f-6304-430e-a8d0-52d0ac1e8fe6`; `SUCCESS` |
| Target | GCP `atlas-513600`; GKE `atlas-dev-cluster`, `us-east1`, namespace `atlas` |

The [pre-merge PR snapshot](evidence/cicd-pr32-20261203/pr-before-merge.json) records approval and passing checks. The [merge record](evidence/cicd-pr32-20261203/pr-merged.json) connects that PR to the deployed main commit. The [timestamped observations](evidence/cicd-pr32-20261203/timeline.jsonl) follow progress throughout the run; polling observations are approximate, while the table below uses GitHub job timestamps from the [final workflow metadata](evidence/cicd-pr32-20261203/workflow-final.json).

## Job timeline

All times below are UTC on December 3, 2026. Deployment started only after the aggregate CI gate passed.

| Job | Started | Finished | Duration | Result |
| --- | --- | --- | --- | --- |
| [Choose CI event](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886/job/144603014627) | 21:11:42 | 21:11:46 | 4s | success |
| [Frontend checks and build](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886/job/144603083546) | 21:11:49 | 21:12:25 | 36s | success |
| [Container builds and HTTP smoke test](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886/job/144603083626) | 21:11:49 | 21:14:47 | 178s | success |
| [Backend tests and coverage](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886/job/144603083666) | 21:11:49 | 21:14:17 | 148s | success |
| [CI passed](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886/job/144604982003) | 21:14:50 | 21:14:53 | 3s | success |
| [Deploy main to GKE / deploy](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886/job/144605040052) | 21:14:58 | 21:19:13 | 255s | success |

## MS4 requirements and evidence

[MS4's CI/testing requirements](https://harvard-iacs.github.io/2026-AC215/milestone4/) call for automated builds, linting, tests and at least 50% backend/API coverage. Cloud deploy-on-merge is additional MS5 overlap and is documented separately below.

| Requirement | Evidence from this run |
| --- | --- |
| Automated build and code checks | Python correctness lint; TypeScript checks; Vite production build; four application Docker image builds |
| Backend/API unit and integration tests | [Backend JUnit](evidence/cicd-pr32-20261203/backend-junit.xml): 974 passed, including disposable PostgreSQL/MongoDB cases |
| Frontend tests | [Frontend JUnit](evidence/cicd-pr32-20261203/frontend-junit.xml): 17 passed |
| Docker integration tests | [Docker JUnit](evidence/cicd-pr32-20261203/docker-junit.xml): 10 passed |
| HTTP system smoke flow | [Complete smoke output](evidence/cicd-pr32-20261203/http-smoke.log): frontend served, proxy reachable, request validated, campaign approved/finished, report/history/events verified |
| Coverage gates and reports | [Measured coverage summary](evidence/cicd-pr32-20261203/coverage-summary.json); 70% overall gate plus 50% for each service/API package; [function/module gap report](evidence/cicd-pr32-20261203/coverage-gaps.md) |
| Repeatable local instructions | [Pipeline guide](../ci-cd.md#local-checks-and-lock-maintenance) and [backend test report](backend-test-report.md) |

The execution totals are parsed from the archived JUnit files into [test-summary.json](evidence/cicd-pr32-20261203/test-summary.json). Marker selection separates the Docker suite from the backend suite; the counts above do not include deselected tests.

## Coverage details

Overall: **7,400/7,893 lines** and **1,827/2,202 branches** covered; combined coverage **91.40%** against a 70% gate. These are distinct from frontend coverage, which is not measured by this backend report.

| Package | Lines + branches | Required | Result |
| --- | --- | --- | --- |
| `atlas_coordinator` | 92.44% | 50% | pass |
| `atlas_coordinator/api` | 94.39% | 50% | pass |
| `atlas_agents` | 92.25% | 50% | pass |
| `atlas_agents/api` | 95.41% | 50% | pass |
| `atlas_harness` | 89.03% | 50% | pass |
| `atlas_harness/api` | 92.73% | 50% | pass |

The repository retains the [complete evidence bundle](../../cicd%20test%20run%20evidence/README.md), including the original ZIP and all extracted contents: coverage XML/JSON/HTML, complete workflow and Cloud Build logs, configuration snapshots and SHA-256 checksums. Compact evidence plus JUnit and coverage-gap reports remain alongside this report.

## Deployment evidence — additional MS5 overlap

The workflow used GitHub OIDC with the `production` environment and dedicated deploy/build identities. Cloud Build produced the four images from the exact tested commit. The [build provenance](evidence/cicd-pr32-20261203/cloud-build-summary.json) and [deployment image mapping](evidence/cicd-pr32-20261203/deploy-images.tsv) record the immutable digests.

Before mutation, [readiness](evidence/cicd-pr32-20261203/preflight-ready.json), [campaign](evidence/cicd-pr32-20261203/preflight-campaigns.json) and [schema](evidence/cicd-pr32-20261203/preflight-schema.json) checks required Google sign-in, no stubbed services, zero active campaigns and database revision `0002_google_sign_in`, matching the release. The [previous image mapping](evidence/cicd-pr32-20261203/previous-images.tsv) was preserved for rollback.

| Deployment | Cloud Build digest | Independent live check |
| --- | --- | --- |
| `atlas-agents` | `sha256:b1ea90f09e38e06a2f0eff3e2bd29b7c0251abb209e6ce0721083b7bd694911c` | ready; exact match |
| `atlas-coordinator` | `sha256:5d880e3b225e63e7c60f33e9bf27794d9481298bb906a88179131d44f22ceee4` | ready; exact match |
| `atlas-harness` | `sha256:838ba559c0f230e555c486651c92600636545e46291958e5f872d989f5615003` | ready; exact match |
| `atlas-frontend` | `sha256:3eb9de191d9636e8a9fddaf1620b7d96414a9dc5ef61b185dc5e184daec2d9f8` | ready; exact match |

After rollout, the workflow's [health](evidence/cicd-pr32-20261203/post-health.json) and [readiness](evidence/cicd-pr32-20261203/post-ready.json) checks passed. An independent check at **21:20:03 UTC** confirmed all four digests, observed Deployment generations and ready replica counts, Google auth, zero active campaigns, schema head and frontend readiness. The deployer's pod-exec authorization remained denied. See [live verification](evidence/cicd-pr32-20261203/production-verification.json), [before state](evidence/cicd-pr32-20261203/deployments-before.json) and [after state](evidence/cicd-pr32-20261203/deployments-after.json).

## Scope and limits

- The HTTP smoke campaign uses real frontend/nginx, coordinator HTTP and disposable databases, with deterministic agent/harness stubs inside the coordinator. The three-service integration test uses real ASGI services with a mocked Gemini SDK and recorded k6 metrics. Neither proves live Gemini quality or real production load behavior.
- The 17 frontend tests are the existing Node unit tests. This record does not claim browser DOM end-to-end coverage; the separate frontend/system-test work from PR #30 is not in this tested commit.
- Production verification was read-only after deployment. No production load campaign or database migration was started. The schema was already at the required revision.
- The workflow targets GKE. The separately hosted Cloud Run frontend was not redeployed by this workflow, so this is not evidence that its public UI changed.
- Rollback has regression-test coverage, but this successful run does not demonstrate an actual production rollback. Campaign preflight is a point-in-time check, not a distributed maintenance lock.
- Continuous training, model promotion and a complete MS4 submission are outside this pipeline evidence. The report/evidence must be included in the team's chosen submission branch; this capture does not itself submit anything to Canvas.

## Retrieve and verify the raw evidence

The [artifact manifest](evidence/cicd-pr32-20261203/artifacts-manifest.json) records GitHub artifact IDs, sizes and timestamps. While GitHub artifacts are retained, a repository collaborator can retrieve them with:

```bash
gh run download 47203991886 --repo SaketSaumya/AC215_SAYJJ --dir pr32-cicd-artifacts
gh run view 47203991886 --repo SaketSaumya/AC215_SAYJJ --log > pr32-cicd.log
```

Download the [original ZIP](../../cicd%20test%20run%20evidence/pr32-20261203.zip), or browse its [extracted contents](../../cicd%20test%20run%20evidence/pr32-20261203/). Open `REPORT.md`, then `artifacts/backend-reports/html/index.html` locally for detailed coverage. `SHA256SUMS` covers its files (excluding the checksum file itself). Check them from the extracted bundle root with `shasum -a 256 -c SHA256SUMS`.
