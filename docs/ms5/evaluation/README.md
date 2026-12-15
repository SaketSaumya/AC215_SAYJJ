# Service evaluations

ATLAS was evaluated against **15 independent open-source services** that the team did not write, in both of its environments: a laptop running Docker Compose and the deployed site on GKE.

## Highlights

- **Request-to-report testing in both environments.** Local campaigns tested five pre-started Docker Compose endpoints with rules/template agents. Cloud campaigns exercised Kubernetes target provisioning as well as k6 execution and reporting; eight applications reached measurement and two failed startup. These runs do not demonstrate Gemini-driven planning.
- **Real applications, not only demo APIs.** Full user journeys passed against an online shop (Juice Shop), an observability platform (Grafana), two vector databases (Qdrant, Chroma) and a notification server (Gotify). All 15 journeys passed for each one.
- **Capacity searches find boundaries.** On the lightweight set, ATLAS located JSON Server's latency boundary between 950 and 1,000 RPS. It confirmed four more services stay within their SLO up to the 1,000 RPS search ceiling, using 32 measured experiments.
- **Failures remain visible.** Three cloud flows failed their completion threshold; their reports record failing steps and HTTP errors or timeouts. Two targets failed startup and required Cloud Logging for diagnosis. Suspected causes are distinguished from measured outcomes; these runs do not exclude all ATLAS faults.
- **Broad API coverage:**
  - **Methods:** GET, POST, PUT, PATCH and DELETE.
  - **Auth:** none, Bearer tokens, HTTP basic auth, a token in the query string, a custom auth header (`xc-auth`). JSON-RPC was configured for Kanboard but not executed because startup failed.
  - **Data passing:** ids saved and reused between steps; JSON and form-encoded bodies.
  - **Unique data:** per-journey records via `{{$id}}` and `{{$uuid}}`.

## The two sets

| | [Five lightweight services](yuanke-20261214/README.md) (Yuanke, 2026-12-14) | [Ten application services](saket-20261215/README.md) (Saket, 2026-12-15) |
|---|---|---|
| **Question** | How much load does each service take, and do simple request journeys work? | Do realistic multi-step journeys work against full applications on the deployed site? |
| **Services** | Podinfo, three echo servers, JSON Server | A shop, an observability platform, two vector databases, a search engine, a no-code database, a project board, a recipe manager, a notification server, a grammar checker |
| **Where** | Pre-started Docker Compose endpoints; rules/template agents and real Harness/k6, no Gemini calls | The deployed site: Cloud Run frontend, GKE Coordinator and Harness, Kubernetes provisioning, k6 as Kubernetes Jobs |
| **Tests per service** | A capacity search (50 → 1,000 RPS, p95 ≤ 50 ms) **and** a journey | A journey |
| **Journey size** | 2 users × 5 journeys, 3–5 steps | 5 users × 3 journeys, 3–6 steps |
| **Target size** | 0.5 CPU, 128 MiB | 0.5 vCPU, 1024 MiB, hardened sandbox (all Linux capabilities dropped) |

## All 15 services

| Service | What it is | Set | Load | Journey |
|---|---|---|---|---|
| [Podinfo](yuanke-20261214/podinfo/README.md) | Kubernetes sample app | lightweight | ✅ within SLO up to 1,000 RPS | ✅ 10/10 |
| [Ealenn Echo-Server](yuanke-20261214/ealen/README.md) | HTTP echo | lightweight | ✅ within SLO up to 1,000 RPS | ✅ 10/10 |
| [mendhak HTTP/HTTPS echo](yuanke-20261214/mendhak/README.md) | HTTP echo | lightweight | ✅ within SLO up to 1,000 RPS | ✅ 10/10 |
| [jmalloc echo-server](yuanke-20261214/jmalloc/README.md) | HTTP echo | lightweight | ✅ within SLO up to 1,000 RPS | ✅ 10/10 |
| [JSON Server](yuanke-20261214/json-server/README.md) | REST CRUD store | lightweight | ✅ **boundary found: 950–1,000 RPS** | ✅ 10/10 |
| [OWASP Juice Shop](saket-20261215/README.md#owasp-juice-shop) | Online shop | application | — | ✅ 15/15, 6-step checkout journey |
| [Grafana](saket-20261215/README.md#grafana) | Observability platform | application | — | ✅ 15/15, 6 steps including live queries |
| [Qdrant](saket-20261215/README.md#qdrant) | Vector database | application | — | ✅ 15/15, search p50 28 ms |
| [Chroma](saket-20261215/README.md#chroma) | Vector database | application | — | ✅ 15/15 |
| [Gotify](saket-20261215/README.md#gotify) | Notification server | application | — | ✅ 15/15, two auth styles |
| [Meilisearch](saket-20261215/README.md#meilisearch) | Search engine | application | — | ❌ FAIL 1/15; search returned `index_not_found`; asynchronous readiness is a hypothesis |
| [LanguageTool](saket-20261215/README.md#languagetool) | Grammar checker | application | — | ❌ FAIL 0/15; requests timed out; resource pressure is a hypothesis |
| [NocoDB](saket-20261215/README.md#nocodb) | No-code database | application | — | ❌ FAIL 1/15; role denials and two sign-up timeouts |
| [Kanboard](saket-20261215/README.md#kanboard-and-mealie) | Project board | application | — | ⚠ STARTUP FAILED; not measured; permission errors recorded |
| [Mealie](saket-20261215/README.md#kanboard-and-mealie) | Recipe manager | application | — | ⚠ STARTUP FAILED; not measured; permission errors recorded |

✅ flow passed · ❌ flow failed its completion threshold · ⚠ target startup failed before load measurement

**In total:** 15 services and 20 primary campaign attempts: 5 capacity searches and 15 flow attempts. Of these, 18 reached measurement (5 capacity campaigns and 13 flows), while 2 failed startup. Ten services passed their final flows; three cloud flows failed. The preserved initial Podinfo expectation failure and the separately reported Juice Shop single-journey trial are additional attempts, excluded from these primary totals; the trial export has not been recovered.

## What the evaluations demonstrate

**The two sets exercise different deployment paths.** Five local targets were started separately using `targets.compose.yml`; ATLAS received existing endpoint URLs and did not create or remove those target containers. On GKE, eight application targets reached measurement and two failed startup. The ten exported cloud campaign records mark their deployments as cleaned up.

**Capacity results are evidence-based.** The capacity planner doubles the load and then bisects between a passing and a failing rate. For JSON Server it narrowed the boundary to 950–1,000 RPS. It reports a boundary only when it has a valid pass and a valid fail on either side, and otherwise reports a lower bound ("within SLO up to 1,000 RPS").

**Journeys find real behaviour in real applications.** Juice Shop's checkout and Grafana's queries are the slowest steps of their journeys, and Gotify's basic-auth calls are slower than its token calls. Each appears clearly in the per-step timings.

**Failure observations guide diagnosis.** The reports preserve these observations:

- Meilisearch's `index_not_found`.
- NocoDB's `ERR_FORBIDDEN … roles: No Access`.
- LanguageTool's 10 s timeouts.
- Podinfo returning 202 instead of the 200 the first journey expected.

The corrected Podinfo expectation demonstrates a test-definition error. NocoDB reports role denials as well as two sign-up timeouts; the role response does not explain those timeouts. Meilisearch task state and a controlled LanguageTool resource/warmup comparison are still needed to confirm the proposed root causes.

**Security comes first in the cloud sandbox.** Targets on GKE run with every Linux capability dropped, no privilege escalation and a restricted seccomp profile. Kanboard and Mealie failed startup with permission errors. Linked startup-log excerpts corroborate the errors; failure under these settings is not a general sandbox-security test or proof that adding a specific capability set is sufficient.

## Future work

Each item below comes directly from a service in these evaluations.

| Proposed improvement | Motivated by | Benefit |
|---|---|---|
| **Surface the container's own failure reason** (pod waiting reason and last log lines) when a target never becomes ready, and skip retries for a crash loop | Kanboard, Mealie | Start-up problems are explained in the report, as journey failures already are |
| **Optional, per-image start-up capabilities** (`CHOWN`, `SETUID`, `SETGID`), approved by an administrator, plus guidance in the user manual | Kanboard, Mealie | Evaluate startup compatibility with narrowly scoped, reviewed permissions while retaining the restrictive default |
| **A "repeat until" option for flow steps**, with a time limit | Meilisearch | Journeys over asynchronous APIs (task queues, indexing, background jobs) can wait for completion |
| **Target size and request timeout as flow settings**, within platform limits | LanguageTool, Grafana | Heavier services can be tested at a realistic size. Flow results then show sizing effects as clearly as capacity searches do. |
| **Shared accounts in flow templates** (sign in once, reuse across journeys) | NocoDB | Journeys fit applications where only the first account is an administrator |
| **Import a flow as JSON** | All ten application flows | Flows can be versioned, shared and re-run without retyping each step |
| **Capacity searches for the application set** | Ten application services | Adds load boundaries to the journey results for full applications |

## Reading the numbers

- **Capacity** comes only from Yuanke's searches. "Within SLO up to 1,000 RPS" means no SLO boundary was found below the search ceiling.
- **Journey latencies** are per-step k6 measurements inside a deliberately small sandbox. They describe the specific journeys and their slow steps, not production capacity or a controlled cross-service benchmark.
- **Comparing the two sets:** they ran on different platforms (local Apple Silicon versus GKE), at different concurrency and memory, so their latencies should not be compared directly.
- **Evidence:** Yuanke's set includes raw k6 artifacts and reproduction inputs in its folder. Saket's set now includes [sanitized report/input exports, raw metric points and matched startup logs](saket-20261215/evidence/README.md). Historical target image digests and the exact ATLAS build at execution time remain unavailable; `latest` tags alone do not reproduce the original images.

Offered RPS is the configured load, not necessarily achieved throughput. For example, Ealen passed at 1,000 offered RPS with 969.6 achieved RPS. JSON Server’s 950–1,000 interval is in offered RPS for `GET /` under the documented short-run local conditions.
