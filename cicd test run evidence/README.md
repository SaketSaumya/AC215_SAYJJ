# CI/CD test run evidence

This folder retains the complete MS4 CI/CD evidence for [PR #32](https://github.com/SaketSaumya/AC215_SAYJJ/pull/32), captured on December 3, 2026. The tested and deployed commit is `1a6171f907e605ccc9918d9aae52b86aa3e15c97`; [workflow run 47203991886](https://github.com/SaketSaumya/AC215_SAYJJ/actions/runs/47203991886) completed successfully.

**1,001 tests passed:** 974 backend, 17 frontend and 10 Docker tests, plus a successful HTTP smoke flow. Backend coverage was **91.40% combined line/branch** and **93.75% line**. All four GKE deployments were independently verified healthy on the build's exact image digests.

## Start here

| Evidence | Location |
| --- | --- |
| Full captured report | [REPORT.md](pr32-20261203/REPORT.md) |
| Maintained MS4 report | [CI/CD verification](../docs/ms4/ci-cd-verification.md) |
| Original downloadable archive | [pr32-20261203.zip](pr32-20261203.zip) |
| Original archive checksum | [SHA-256](pr32-20261203.zip.sha256) |
| Extracted archive, all 225 files | [pr32-20261203/](pr32-20261203/) |
| Original test and deployment artifacts | [artifacts/](pr32-20261203/artifacts/) |
| Detailed HTML coverage | [coverage index](pr32-20261203/artifacts/backend-reports/html/index.html) — download/open locally; GitHub shows HTML source |
| Complete workflow and build logs | [workflow.log](pr32-20261203/workflow.log), [cloud-build.log](pr32-20261203/cloud-build.log) |
| Progress captured throughout the run | [timeline.jsonl](pr32-20261203/timeline.jsonl), [snapshots/](pr32-20261203/snapshots/) |
| Exact tested pipeline configuration | [tested-source/](pr32-20261203/tested-source/) |
| Independent production verification | [production-verification.json](pr32-20261203/curated/production-verification.json) |

The archive and extracted files are preserved byte for byte, including the original report, metadata and checksum manifest. References inside the captured README/report describe the state when the bundle was created; this folder now retains the complete evidence in Git, in addition to the compact copies under `docs/ms4/evidence/`.

## Verify integrity

From the repository root:

```bash
cd 'cicd test run evidence'
shasum -a 256 -c pr32-20261203.zip.sha256
cd pr32-20261203
shasum -a 256 -c SHA256SUMS
```

This is historical evidence for the commit and run above, not a claim about every later release. Deployment verification covers GKE; the separate Cloud Run frontend was not redeployed. The report documents the use of agent/harness stubs, frontend-test scope and other limits.
