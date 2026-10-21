# QuickPizza end-to-end run — 20 October 2026 (America/New_York)

Run through the real frontend on localhost:3000, using the updated conversation and failure-explanation UI. Started in the evening of October 20; UTC log timestamps fall on October 21. No mocked agents or harness were used for this run. The existing UI's MOCK badges refer to development/demo UI labels; Docker target containers, k6 execution, and Gemini calls were real. Request understanding and provisioning used Gemini; planning and result analysis used the configured rules backends.

## Inputs

- Image: `ghcr.io/grafana/quickpizza-local:latest`, port `3333`, readiness path `/`.
- Endpoint: `GET /api/doughs` with QuickPizza's public demo Authorization header supplied in the natural-language description. Exported text logs redact the header; screenshots of the form show the public demo value. No private Gemini key was entered or captured.
- Three campaigns: 1,000 / 4,000 / 8,000 requests per second.
- p95 target: 50 ms; error limit: 1%.
- Each campaign: one measured 20-second experiment with a 5-second warmup; maximum concurrency 1,000; rate ceiling 10,000.
- Each sandbox: 0.5 vCPU, 256 MB, one container. Total configured budget $6, split $2 per campaign. Budget accounting is the platform's estimate, not a cloud bill.
- Session: `a03a4901-3751-425e-83cf-d51a0f76b4c1`.
- Main campaign: `d9b90a97-4b71-4132-bfb1-b660783ebc99`.

## Outcomes

| Requested RPS | Achieved RPS | p95 ms | HTTP errors | Evidence | Stop reason |
| ---: | ---: | ---: | ---: | --- | --- |
| 1,000 | 1,000.05 | 1.67 | 0.00% | VALID | OBJECTIVE_REACHED |
| 4,000 | 1,551.05 | 1,302.17 | 0.00% | PARTIAL | INSUFFICIENT_INFORMATION |
| 8,000 | 1,448.00 | 1,587.92 | 0.00% | PARTIAL | INSUFFICIENT_INFORMATION |

The 1k test passed. The 4k and 8k tests did not establish performance at their requested rates: measured throughput was lower, iterations were dropped, and measured p95 exceeded 50 ms. Successful HTTP responses alone do not establish capacity. These results do not identify the bottleneck. All targets and generators shared the laptop, and execution overlapped only where preparation completed in time; tests were not synchronized to start simultaneously.

## What happened

1. Rebuilt/restarted frontend and coordinator with the readability changes; retained the running agents/harness and Gemini configuration.
2. Entered the workload and authentication in the description. The initial preview encountered Gemini 503 high demand and timed out; a retry succeeded. Both are captured.
3. The form populated all three rates, endpoint, latency target, headers and budget.
4. Left the port unspecified to exercise the actual clarification flow. ATLAS asked which port the container listens on; answered 3333 in the chat. The readable You / ATLAS history is captured.
5. Reviewed each validated campaign and approved the request once. Three isolated targets and three k6 runs were created. Campaigns prepared independently (the 4k experiment ran while the others were still preparing).
6. All campaigns completed, and all three target deployments were cleaned up. The results correctly distinguish incomplete high-load evidence from the successful 1k test.

## Captured evidence

- Numbered PNG screenshots in this directory cover input, auto-filled settings, questions/replies, validation, review, live execution, individual results, failure diagnostics, cleanup, generated Compose, and combined results.
- `../../logs/quickpizza-2026-10-20/` contains time-window application logs, each campaign's events/messages/specs/plans/deployments/evidence/report, complete retained k6 stdout/stderr/summary and sanitized script, plus sampled QuickPizza container logs compressed as `.log.gz`.
- Raw per-request k6 metrics remain in the original ignored `runtime-artifacts/` paths referenced by each experiment JSON; they were not duplicated into the repository.
- QuickPizza container logs were sampled every two seconds before automatic cleanup and may omit final shutdown lines. The retained k6 stdout/stderr files are the authoritative execution logs.
- Shared application logs may include background polling from other open tabs during this time window. Campaign JSON subfolders are scoped to this request.

## Observations for follow-up

- The initial slow Gemini call surfaced as “The coordinator is not reachable”; that wording does not explain the provider failure.
- Review marks the split budget as DEFAULT even though the total budget was supplied in the description.
- On a narrow browser panel, the plan table wraps long values heavily. Screenshots preserve the actual UI without altering it.
- Results include both the recorded stop explanation and a friendlier measurement explanation, which can be repetitive.

No changes were committed or pushed as part of this run.
