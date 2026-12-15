# podinfo: local capacity and journey evaluation

Source: [https://github.com/stefanprodan/podinfo](https://github.com/stefanprodan/podinfo) · Image: `stefanprodan/podinfo:6.7.1`.

**Capacity:** Passed at 1000 offered RPS; boundary not reached. This is for `GET /`, p95 ≤ 50 ms and errors ≤ 1%, under the [shared test conditions](../README.md#conditions). It is an SLO boundary, not a process-crash threshold.

Campaign: `1240694c-c3d9-49d1-81e2-6881eb1ce799` · stop: `NO_FEASIBLE_EXPERIMENT`.

| Offered RPS | Achieved RPS | p95 ms | Error rate | Quality | SLO |
|---:|---:|---:|---:|---|---|
| 50 | 50.0 | 0.7943 | 0.00% | VALID | PASS |
| 100 | 100.0 | 0.5681 | 0.00% | VALID | PASS |
| 200 | 200.0 | 0.5565 | 0.00% | VALID | PASS |
| 400 | 400.9 | 0.7359 | 0.00% | VALID | PASS |
| 800 | 800.0 | 0.4184 | 0.00% | VALID | PASS |
| 1000 | 1000.0 | 0.5252 | 0.00% | VALID | PASS |

**Journey:** Check health → Read instance version → Echo order. **PASS 10/10** journeys.

Campaign: `da537469-a3db-4870-8789-21eb63502802`.

| Step | HTTP | Succeeded | Failed | p95 ms |
|---|---|---:|---:|---:|
| Check health | GET `/healthz` | 10 | 0 | 0.8 |
| Read instance version | GET `/` | 10 | 0 | 0.6 |
| Echo order | POST `/echo` | 10 | 0 | 0.5 |

Evidence: [capacity report](capacity/report.json), [capacity input](capacity/request.json), [capacity experiments](capacity/experiments.json), [capacity events](capacity/events.json), [journey report](journey/report.json), [journey input](journey/request.json), [journey events](journey/events.json). Each campaign folder includes k6 logs, compressed raw metrics and a SHA-256 artifact index.

The [initial journey](journey-initial-status-mismatch/report.json) failed because the test expected HTTP 200 from `/echo`; Podinfo correctly returned 202. The corrected journey expects 202 and passes. The initial input, report and raw artifacts are preserved; this was a test-definition error, not a discovered upstream bug.
