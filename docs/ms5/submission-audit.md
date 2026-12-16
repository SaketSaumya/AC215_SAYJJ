# Final submission audit

Checked 2026-12-15 ET against `main` commit `016d30b446e504d1ec64d41c813ef714d689bb0b` and the [MS5 requirements](https://harvard-iacs.github.io/2026-AC215/milestone5/). This is a dated repository audit, not confirmation of a course-portal submission. [Machine-readable observations](evidence/submission-audit.json).

## Requirement status

| Area | Repository evidence and status | Remaining action |
|---|---|---|
| Kubernetes and manual replica scaling | Implemented; [recorded 1 → 2 → 1 readiness](scaling.md) | Retain the dated commands/logs; this is replica scaling, not a throughput benchmark |
| Container unit tests and API integration on PRs | Implemented in [CI](../../.github/workflows/ci.yml); latest main test jobs passed | Database containers use upstream images and connected integration checks; GPU inference is mocked in model-contract tests |
| Backend/API line coverage and documented gaps | **93.77% backend / 95.85% API** in latest main artifacts; both explicitly gated at 70% | [Download backend-reports](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/49643202113) for current uncovered modules/functions |
| Main-triggered Kubernetes deployment | Enabled; previous main releases succeeded | Latest main release was blocked by active campaigns before mutation; retry only when they are finished |
| ML data preparation, training, evaluation and promotion | Pipeline and threshold checks exist; historical training evidence exists | **Incomplete live automation:** ML flag/identity/endpoint setup and a successful automated training/promotion run remain outstanding |
| Setup, deployment, usage and limitations | Root README and linked runbooks present | Cleanup branch corrects obsolete descriptions; keep main as the final submission target |
| Six-minute, ≥720p MP4 | Recording script only; no MP4 or completed video link found on main | Record/export or supply the completed external submission link; a slide deck is not the video |
| 600–800-word blog with visual | [690-word draft](blog.md), excluding the Mermaid block | Publish/share its final link and verify the diagram renders at that destination |
| Public app and QR | Homepage, health and readiness returned HTTP 200; Google auth enabled, no stub services; [QR present](app-qr.svg) | Health checks do not replace a fresh signed-in demo |
| Forms and showcase/portal submission | Not verifiable from Git | Team must confirm personal forms, participation and submitted deliverable links |

## Current release distinction

[Main run 49643202113](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/49643202113) passed backend, frontend, model-contract, container, HTTP integration and browser-system tests, including `CI passed`. Deployment then refused to proceed because campaigns were active and recorded `failed_before_mutation`. This is the release guard working, not a failing application test. Do not remove the guard to obtain a green run. The public app was healthy during this audit, but that does not establish that this main commit was deployed.

The [ML release workflow](../../.github/workflows/ml-retrain.yml) is gated by `ML_RELEASE_ENABLED == 'true'`. That variable was absent in repository and production-environment settings; the latest listed ML run was skipped. Existing source code and historical Vertex training do not establish that the new automatic release path has run successfully. New-data triggering requires committing a versioned data-source manifest; arbitrary GCS changes alone do not trigger it. [Setup and acceptance thresholds](ml-release.md).

## Work that is not on main

- [PR #46](https://github.com/SaketSaumya/AC215_SAYJJ/pull/46): expanded 15-service evaluations.
- [PR #47](https://github.com/SaketSaumya/AC215_SAYJJ/pull/47): corrections and verified cloud evidence, targeting #46's branch. Incorporate #47 before merging #46.
- The root README links the hosted presentation. Its source and the shorter talk variant live on presentation branches, not main. If source preservation on main is intended, merge the chosen version deliberately; the five-minute talk is not evidence of a six-minute recorded video.
- The audit/cleanup changes themselves remain on `codex/final-submission-cleanup` until reviewed and merged.

## Cleanup performed

The baseline contained 658 tracked files totaling about 9.3 MB. No tracked virtual environments, node_modules trees, runtime artifact directories or video binaries were found. Exact duplicates were inspected in context rather than deleted solely because their bytes matched.

Removed nine obsolete scaffolding files:

- The two-file `shared/storage` shell had no implementation, package metadata or imports. Artifact I/O is implemented in the Harness's Kubernetes executor and result retrieval code; documentation now points there.
- `shared/contracts/atlas_contracts/common.py`, `events.py` and `policy.py` contained only reservation docstrings, with no imports or active definitions. Current policy/evidence interfaces are documented at their actual locations.
- Four test-directory READMEs still claimed no tests or runtime existed. They were identical scaffolding; service guides and actual test suites remain.

Updated package docstrings that incorrectly said implemented agents, executor and validators were pending. Corrected the manual's obsolete descriptions of policy/result processing/analysis, the frontend's outdated target-source claims, and planning/API/workflow references to removed design paths. Repaired four broken links to the removed CI/CD archive by pointing to its verified immutable Git revision. No runtime behavior was changed.

## Retained intentionally

- Coordinator stubs and the request-understanding stub are imported by real contract/integration tests and support documented offline development.
- `src/frontend/src/lib/mocks.ts` is imported by the live New Test calibration preview. All runtime frontend modules are reachable from the entry point; the preview and result placeholders are active product limitations, not dead files.
- `ml/request-extraction/pipeline.yaml` is explicitly documented historical MS3 evidence. New releases compile a fresh pipeline. Historical screenshots, PDFs, dated results and failed-attempt evidence preserve provenance.
- Repeated request fixtures and one identical JUnit report belong to separate dated evidence bundles; removing them would make those bundles incomplete.
- Corpus files and agent prompts are runtime inputs. Smoke scripts, Docker/Kubernetes fixtures, Pulumi code and model tests serve distinct execution paths.
- Old remote branches are shared team history. This cleanup does not delete teammates' branches or local worktrees.

## Validation

The non-Docker/non-database backend suite passed **967 tests plus 6 subtests**: 952 passed in the initial sandboxed run; 15 tests requiring local socket/process permissions passed on a targeted rerun. Another 98 database/Docker tests were deselected locally. Changed Python files passed Flake8; all tracked Python sources parsed, removed placeholders had no imports, and relative Markdown file links were checked. No live campaign or deployment was triggered. Current-main CI coverage figures above are dated GitHub evidence, not coverage of later edits.
