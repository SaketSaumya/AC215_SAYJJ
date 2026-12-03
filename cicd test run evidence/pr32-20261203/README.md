# PR #32 MS4 CI/CD evidence bundle

Start with [REPORT.md](REPORT.md).

- `artifacts/`: original backend, frontend, container and deployment reports.
- `artifacts/backend-reports/html/index.html`: detailed interactive coverage report.
- `workflow.log` and `cloud-build.log`: complete execution/build logs.
- `snapshots/` and `timeline.jsonl`: progress captured throughout the run.
- `tested-source/`: exact workflow, coverage and release-check configuration at the merged commit.
- `curated/`: compact evidence also prepared for the repository.
- `SHA256SUMS`: file integrity checksums; run `shasum -a 256 -c SHA256SUMS` here.

Scope is GKE deployment; the separate public Cloud Run frontend was not redeployed.

Repository evidence review: [PR #33](https://github.com/SaketSaumya/AC215_SAYJJ/pull/33), commit `e8ef1d8`. This is separate from the successfully deployed app commit.
