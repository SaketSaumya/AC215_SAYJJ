# ATLAS feasibility: a bounded public-project sample

**Final sample: 3/3 verified campaigns (100% observed completion), across three public projects.** This means ATLAS provisioned the target, executed real k6 requests, persisted valid evidence and a report, and cleaned up. It does **not** mean 100% AI accuracy, arbitrary-repository support or production capacity.

Run: December 14, 2026 UTC; application source `7ef3dfc680791f09939329a1173a75af7738ef33`. Local Docker on macOS/Apple Silicon; isolated Compose project `atlas-evaluation`, rules/template agents, real Coordinator/Harness/databases/k6, no model API calls. Each campaign requested one experiment at 10 RPS, at most 30 seconds and a $0.10 accounting budget. Each measured interval was 20 seconds after 5 seconds of warmup. The accounting budget is not a measured cloud bill.

## Catalog and measured outcomes

| Public source | Target actually tested | Requests | Achieved RPS | p95 latency | HTTP error rate | Campaign + cleanup |
|---|---|---:|---:|---:|---:|---|
| [grafana/quickpizza](https://github.com/grafana/quickpizza) | Local upstream image, pinned digest; `GET /` | 200 | 10 | 1.851 ms | 0% | PASS |
| [mccutchen/go-httpbin](https://github.com/mccutchen/go-httpbin) | Local upstream v2.15.0 image, pinned digest; `GET /` | 200 | 10 | 1.142 ms | 0% | PASS |
| [traefik/whoami](https://github.com/traefik/whoami) | Git clone/build, commit `7e57190724ca7c0a74aa7f878b6cefe13b11994f` (v1.11.0); `GET /` | 200 | 10 | 2.380 ms | 0% | PASS |

[Machine-readable results and exact target references](evidence/feasibility-20261214-final/results.json), JUnit outcomes and individual campaign reports are in [the evidence directory](evidence/feasibility-20261214-final/). Results include campaign IDs, timings, quality status, status-code counts and cleanup assertions. Measurements are environment-specific, not a ranking of these projects. The first two rows test upstream container distributions; only whoami demonstrates building source through ATLAS.

**Full attempt history:** the [initial trial](evidence/feasibility-20261214/results.json) completed QuickPizza and go-httpbin but stopped whoami before execution. The evaluation guard expected `git_repo`; ATLAS normalized that to its supported `docker_image` + `git` representation. The catalog was corrected, targets pinned, and the full three-project sample rerun. Across both attempts, **5/6 campaigns passed the verification tool (83.33%)**; the initial guard failure remains in the evidence. The final 3/3 is a corrected-tool sample, not a removal of failed data.

## Reproduce

Requires Python 3.12, Docker with Compose 2.24.4+ (`!override` support), free ports 3100/19000/19100/19200/25432/37017, and network access to pull images/clone the pinned Git commit. Run from the repository root. Do not run two evaluations simultaneously.

```bash
docker network inspect atlas-local >/dev/null 2>&1 || docker network create atlas-local
# Build once per application image; migrate shares the Coordinator image.
docker compose -p atlas-evaluation -f infra/compose/docker-compose.yml \
  -f infra/compose/docker-compose.evaluation.yml \
  build coordinator agents-service harness-service frontend
docker compose -p atlas-evaluation -f infra/compose/docker-compose.yml \
  -f infra/compose/docker-compose.evaluation.yml up -d --no-build
python3.12 scripts/evaluate_feasibility.py --output reports/feasibility
# Review results.json, each JUnit file and each saved report, even if the command fails.
docker compose -p atlas-evaluation -f infra/compose/docker-compose.yml \
  -f infra/compose/docker-compose.evaluation.yml down --volumes
```

The override removes the credentials env-file, fixes agent modes, uses distinct image tags, ports and database volumes, and keeps real service execution enabled. The external `atlas-local` network is shared with Harness-created targets; target names include campaign IDs. Do not remove that network while another ATLAS stack uses it. Stop/cleanup runs on ordinary campaign failure. If interrupted or killed, inspect campaign/deployment state and clean remaining test targets before another evaluation. Raw local runtime files live in `runtime-artifacts/` and are not committed.

## What this establishes, and what to expand

Completion percentage = verified completed campaigns ÷ all attempted campaigns in the named sample. A target failing its SLO can still be a successful platform execution: distinguish target assertions from ATLAS execution, valid evidence, report persistence and cleanup.

This sample covers simple fixed-RPS HTTP characterization, image deployment and one Git build. It does not measure Google login, complex authenticated journeys, AI request interpretation, long-duration reliability, distributed load, automatic scaling or all Git repositories. Three hand-selected targets and one final run per target provide no useful universal compatibility estimate.

The [earlier user-flow evaluation](../ms4/user-flow-test-report.md), dated November 25, covers nine campaigns across five services, including Swagger Petstore and Restful-Booker. It includes correctly reported target-flow failures. It is separate historical evidence, not rerun here. Useful next samples are stateful Petstore/Booker journeys, expected failures, authentication and rate limits, repeated trials, and a larger preregistered repo list. Use locally deployed copies and record every attempt, source revision, environment, agent mode and cleanup outcome.
