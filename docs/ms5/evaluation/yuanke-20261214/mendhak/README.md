# mendhak: local capacity and journey evaluation

Source: [https://github.com/mendhak/docker-http-https-echo](https://github.com/mendhak/docker-http-https-echo) · Image: `mendhak/http-https-echo:37`.

**Capacity:** Passed at 1000 offered RPS; boundary not reached. This is for `GET /`, p95 ≤ 50 ms and errors ≤ 1%, under the [shared test conditions](../README.md#conditions). It is an SLO boundary, not a process-crash threshold.

Campaign: `bc6e68ff-d1d0-4c42-96b6-31bd2fa69875` · stop: `NO_FEASIBLE_EXPERIMENT`.

| Offered RPS | Achieved RPS | p95 ms | Error rate | Quality | SLO |
|---:|---:|---:|---:|---|---|
| 50 | 50.0 | 5.8863 | 0.00% | VALID | PASS |
| 100 | 100.0 | 4.6536 | 0.00% | VALID | PASS |
| 200 | 196.4 | 3.9463 | 0.00% | VALID | PASS |
| 400 | 400.0 | 2.9328 | 0.00% | VALID | PASS |
| 800 | 800.0 | 2.9112 | 0.00% | VALID | PASS |
| 1000 | 999.8 | 3.4039 | 0.00% | VALID | PASS |

**Journey:** Discover request endpoint → Submit order payload → Follow saved request path. **PASS 10/10** journeys.

Campaign: `f62cc30c-80b6-4fb2-8eea-41d9cc7a1949`.

| Step | HTTP | Succeeded | Failed | p95 ms |
|---|---|---:|---:|---:|
| Discover request endpoint | GET `/` | 10 | 0 | 5.4 |
| Submit order payload | POST `/orders/{{$id}}` | 10 | 0 | 4.9 |
| Follow saved request path | GET `/orders/{{$id}}` | 10 | 0 | 4.2 |

Evidence: [capacity report](capacity/report.json), [capacity input](capacity/request.json), [capacity experiments](capacity/experiments.json), [capacity events](capacity/events.json), [journey report](journey/report.json), [journey input](journey/request.json), [journey events](journey/events.json). Each campaign folder includes k6 logs, compressed raw metrics and a SHA-256 artifact index.
