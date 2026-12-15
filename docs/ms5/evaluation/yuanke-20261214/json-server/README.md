# json-server: local capacity and journey evaluation

Source: [https://github.com/clue/docker-json-server](https://github.com/clue/docker-json-server) · Image: `clue/json-server:latest`.

**Capacity:** 950–1000 offered RPS SLO interval. This is for `GET /`, p95 ≤ 50 ms and errors ≤ 1%, under the [shared test conditions](../README.md#conditions). It is an SLO boundary, not a process-crash threshold.

Campaign: `8d6e91ab-cb8a-4bc9-bc18-e1b8d38a014c` · stop: `OBJECTIVE_REACHED`.

| Offered RPS | Achieved RPS | p95 ms | Error rate | Quality | SLO |
|---:|---:|---:|---:|---|---|
| 50 | 50.0 | 3.5330 | 0.00% | VALID | PASS |
| 100 | 100.0 | 2.7726 | 0.00% | VALID | PASS |
| 200 | 200.0 | 2.2185 | 0.00% | VALID | PASS |
| 400 | 400.0 | 16.3153 | 0.00% | VALID | PASS |
| 800 | 800.0 | 21.3366 | 0.00% | VALID | PASS |
| 1000 | 998.5 | 56.7964 | 0.00% | VALID | FAIL |
| 900 | 900.1 | 34.6090 | 0.00% | VALID | PASS |
| 950 | 927.1 | 43.2002 | 0.00% | VALID | PASS |

**Journey:** Create post → Read own post → Update own post → Delete own post → Confirm removed. **PASS 10/10** journeys.

Campaign: `8cd689e5-15de-4bad-a258-3a0f6d195d98`.

| Step | HTTP | Succeeded | Failed | p95 ms |
|---|---|---:|---:|---:|
| Create post | POST `/posts` | 10 | 0 | 29.4 |
| Read own post | GET `/posts/{{post_id}}` | 10 | 0 | 9.5 |
| Update own post | PATCH `/posts/{{post_id}}` | 10 | 0 | 2.4 |
| Delete own post | DELETE `/posts/{{post_id}}` | 10 | 0 | 3.5 |
| Confirm removed | GET `/posts/{{post_id}}` | 10 | 0 | 2.3 |

Evidence: [capacity report](capacity/report.json), [capacity input](capacity/request.json), [capacity experiments](capacity/experiments.json), [capacity events](capacity/events.json), [journey report](journey/report.json), [journey input](journey/request.json), [journey events](journey/events.json). Each campaign folder includes k6 logs, compressed raw metrics and a SHA-256 artifact index.

This image runs under amd64 emulation on Apple Silicon. Its 950–1000 RPS SLO interval applies to the homepage workload and this constrained local setup, not to all JSON Server API operations or native production hardware.
