# ealen: local capacity and journey evaluation

Source: [https://github.com/Ealenn/Echo-Server](https://github.com/Ealenn/Echo-Server) · Image: `ealen/echo-server:0.9.2`.

**Capacity:** Passed at 1000 offered RPS; boundary not reached. This is for `GET /`, p95 ≤ 50 ms and errors ≤ 1%, under the [shared test conditions](../README.md#conditions). It is an SLO boundary, not a process-crash threshold.

Campaign: `eb1670e3-2764-4d02-844c-265df80c1936` · stop: `NO_FEASIBLE_EXPERIMENT`.

| Offered RPS | Achieved RPS | p95 ms | Error rate | Quality | SLO |
|---:|---:|---:|---:|---|---|
| 50 | 50.0 | 4.2935 | 0.00% | VALID | PASS |
| 100 | 100.0 | 4.2297 | 0.00% | VALID | PASS |
| 200 | 200.0 | 3.4775 | 0.00% | VALID | PASS |
| 400 | 400.0 | 3.3907 | 0.00% | VALID | PASS |
| 800 | 799.8 | 3.6324 | 0.00% | VALID | PASS |
| 1000 | 969.6 | 18.2326 | 0.00% | VALID | PASS |

**Journey:** Submit order → Read order request → Update order request. **PASS 10/10** journeys.

Campaign: `692f297b-9212-4afc-8fbc-7abb4fcc6505`.

| Step | HTTP | Succeeded | Failed | p95 ms |
|---|---|---:|---:|---:|
| Submit order | POST `/orders` | 10 | 0 | 12 |
| Read order request | GET `/orders/{{order_id}}` | 10 | 0 | 4.7 |
| Update order request | PUT `/orders/{{order_id}}` | 10 | 0 | 5.2 |

Evidence: [capacity report](capacity/report.json), [capacity input](capacity/request.json), [capacity experiments](capacity/experiments.json), [capacity events](capacity/events.json), [journey report](journey/report.json), [journey input](journey/request.json), [journey events](journey/events.json). Each campaign folder includes k6 logs, compressed raw metrics and a SHA-256 artifact index.
