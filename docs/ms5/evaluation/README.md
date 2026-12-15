# Service evaluations

ATLAS was tested against **15 independent open-source services** that the team did not write. The tests come in two complementary sets:

| | [Five lightweight services](yuanke-20261214/README.md) (Yuanke, 2026-12-14) | [Ten application services](saket-20261215/README.md) (Saket, 2026-12-15) |
|---|---|---|
| **Question** | How much load does each service take, and do simple request journeys work? | Do realistic multi-step journeys work against full applications on the deployed site? |
| **Services** | Podinfo, three echo servers, JSON Server | A shop, an observability platform, two vector databases, a search engine, a no-code database, a project board, a recipe manager, a notification server, a grammar checker |
| **Where** | Local Docker Compose, real agents and Harness, no cloud resources | The deployed site: Cloud Run frontend, GKE Coordinator and Harness, Kubernetes provisioning, k6 as Kubernetes Jobs |
| **Tests per service** | A capacity search (50 → 1,000 RPS, p95 ≤ 50 ms) **and** a journey | A journey |
| **Journey size** | 2 users × 5 journeys, 3–5 steps | 5 users × 3 journeys, 3–6 steps |
| **Target size** | 0.5 CPU, 128 MiB | 0.5 vCPU, 1024 MiB, all Linux capabilities dropped |

## All 15 services

| Service | What it is | Set | Load | Journey |
|---|---|---|---|---|
| [Podinfo](yuanke-20261214/podinfo/README.md) | Kubernetes sample app | lightweight | ≥ 1,000 RPS, no SLO bound found | ✅ 10/10 |
| [Ealenn Echo-Server](yuanke-20261214/ealen/README.md) | HTTP echo | lightweight | ≥ 1,000 RPS, no SLO bound found | ✅ 10/10 |
| [mendhak HTTP/HTTPS echo](yuanke-20261214/mendhak/README.md) | HTTP echo | lightweight | ≥ 1,000 RPS, no SLO bound found | ✅ 10/10 |
| [jmalloc echo-server](yuanke-20261214/jmalloc/README.md) | HTTP echo | lightweight | ≥ 1,000 RPS, no SLO bound found | ✅ 10/10 |
| [JSON Server](yuanke-20261214/json-server/README.md) | REST CRUD store | lightweight | **950–1,000 RPS** SLO boundary | ✅ 10/10 |
| [OWASP Juice Shop](saket-20261215/README.md#owasp-juice-shop) | Online shop | application | — | ✅ 15/15, checkout p95 3.6 s |
| [Grafana](saket-20261215/README.md#grafana) | Observability platform | application | — | ✅ 15/15, query p95 5.2 s |
| [Qdrant](saket-20261215/README.md#qdrant) | Vector database | application | — | ✅ 15/15, search p50 28 ms |
| [Chroma](saket-20261215/README.md#chroma) | Vector database | application | — | ✅ 15/15, query p50 0.5 s |
| [Gotify](saket-20261215/README.md#gotify) | Notification server | application | — | ✅ 15/15 |
| [Meilisearch](saket-20261215/README.md#meilisearch) | Search engine | application | — | ❌ 1/15: searched before indexing finished |
| [NocoDB](saket-20261215/README.md#nocodb) | No-code database | application | — | ❌ 1/15: test-definition error (account roles) |
| [LanguageTool](saket-20261215/README.md#languagetool) | Grammar checker | application | — | ❌ 0/15: requests over 10 s at 0.5 vCPU |
| [Kanboard](saket-20261215/README.md#kanboard-and-mealie) | Project board | application | — | ⛔ image cannot start without Linux capabilities |
| [Mealie](saket-20261215/README.md#kanboard-and-mealie) | Recipe manager | application | — | ⛔ image cannot start without Linux capabilities |

**In total:** 15 services, 20 measured campaigns (5 capacity searches, 15 journeys). 10 journeys passed, 3 failed with a correct per-step diagnosis, and 2 targets could not start in the Kubernetes sandbox.

## What the two sets show together

**ATLAS works end to end in both environments.** The same request, plan, deploy, k6, evidence and report pipeline ran on a laptop (Compose) and on the deployed site (GKE), and it deployed 13 of the 15 container images it was given.

**Failures are diagnosed at the right step.** Each failing journey named the step, the HTTP status and a response sample:

- Meilisearch's `index_not_found`.
- NocoDB's `ERR_FORBIDDEN … roles: No Access`.
- LanguageTool's 10 s timeouts.
- Podinfo's 202-instead-of-200 in Yuanke's first attempt.

Two of these were mistakes in the test, not the service (Podinfo and NocoDB). The report made both obvious without opening logs.

**The default target size suits sample services but not full applications.** On 0.5 CPU, the echo services and Podinfo stayed under 20 ms at p95 up to 1,000 RPS. On 0.5 vCPU, the applications took hundreds of milliseconds per step with only 5 concurrent users, and Grafana and Juice Shop reached multi-second p95s. LanguageTool could not answer within 10 s at all.

**Journeys covered a wide range of API styles:**

- **Methods:** GET, POST, PUT, PATCH and DELETE.
- **Auth:** none, Bearer tokens, HTTP basic auth, a token in the query string, a custom auth header (`xc-auth`) and JSON-RPC over one endpoint.
- **Data passing:** ids saved and reused between steps; form-encoded and JSON bodies.
- **Unique data:** per-journey records via `{{$id}}` and `{{$uuid}}`.

## Improvements the evaluations point to

| Improvement | Why |
|---|---|
| Report the pod's waiting reason and last log lines when a target never becomes ready, and do not retry a crash loop | Kanboard and Mealie were reported as a "Kubernetes API … TimeoutError" and retried for about 17 minutes |
| Document, or make optional, the capabilities that common images need at start-up (`CHOWN`, `SETUID`, `SETGID`) | Kanboard and Mealie start under Compose but not in the Kubernetes sandbox |
| A "repeat until" option for a flow step | Asynchronous APIs such as Meilisearch's task queue |
| Let a flow set target CPU, memory and the request timeout, within platform limits | LanguageTool, Grafana, NocoDB sign-up |
| Import a flow as JSON | Each of the ten application flows was typed field by field |

## Reading the numbers

- **Capacity** comes only from Yuanke's searches. "≥ 1,000 RPS" means no SLO boundary was found below the search ceiling.
- **Journey latencies** are per-step k6 measurements inside a deliberately small sandbox. They are useful for comparing steps and services under the same conditions, not as production capacity.
- **Comparing the two sets:** they ran on different platforms (local Apple Silicon versus GKE), at different concurrency and memory, so their latencies should not be compared directly.
- **Evidence:** Yuanke's set includes raw k6 artifacts and reproduction inputs in its folder. Saket's set lists the campaign IDs, whose full reports are on the deployed site.
