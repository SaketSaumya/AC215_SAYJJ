# jmalloc: local capacity and journey evaluation

Source: [https://github.com/jmalloc/echo-server](https://github.com/jmalloc/echo-server) · Image: `jmalloc/echo-server:latest`.

**Capacity:** Passed at 1000 offered RPS; boundary not reached. This is for `GET /`, p95 ≤ 50 ms and errors ≤ 1%, under the [shared test conditions](../README.md#conditions). It is an SLO boundary, not a process-crash threshold.

Campaign: `cc9bbae7-008f-480b-8fc1-301300696316` · stop: `NO_FEASIBLE_EXPERIMENT`.

| Offered RPS | Achieved RPS | p95 ms | Error rate | Quality | SLO |
|---:|---:|---:|---:|---|---|
| 50 | 50.0 | 0.8845 | 0.00% | VALID | PASS |
| 100 | 100.0 | 0.6396 | 0.00% | VALID | PASS |
| 200 | 200.0 | 0.5697 | 0.00% | VALID | PASS |
| 400 | 400.0 | 0.5189 | 0.00% | VALID | PASS |
| 800 | 799.6 | 3.0924 | 0.00% | VALID | PASS |
| 1000 | 998.6 | 0.5242 | 0.00% | VALID | PASS |

**Journey:** Open echo service → Submit request → Follow up request. **PASS 10/10** journeys.

Campaign: `2f6acf27-08fc-4895-a232-0ff2dd9dd5b2`.

| Step | HTTP | Succeeded | Failed | p95 ms |
|---|---|---:|---:|---:|
| Open echo service | GET `/` | 10 | 0 | 0.9 |
| Submit request | POST `/orders/{{$id}}` | 10 | 0 | 0.6 |
| Follow up request | GET `/orders/{{$id}}` | 10 | 0 | 0.4 |

Evidence: [capacity report](capacity/report.json), [capacity input](capacity/request.json), [capacity experiments](capacity/experiments.json), [capacity events](capacity/events.json), [journey report](journey/report.json), [journey input](journey/request.json), [journey events](journey/events.json). Each campaign folder includes k6 logs, compressed raw metrics and a SHA-256 artifact index.
