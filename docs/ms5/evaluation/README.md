# Service evaluations

ATLAS was evaluated against **15 independent open-source services** that the team did not write, in both of its environments: a laptop running Docker Compose and the deployed site on GKE.

## Highlights

- **Works end to end in both environments.** The same pipeline (request, plan, policy check, deploy, k6, evidence, report) ran on a laptop and on the deployed site, against services written in Go, Node.js, Rust and Java.
- **Real applications, not only demo APIs.** Full user journeys passed against an online shop (Juice Shop), an observability platform (Grafana), two vector databases (Qdrant, Chroma) and a notification server (Gotify). All 15 journeys passed for each one.
- **Capacity searches find boundaries.** On the lightweight set, ATLAS located JSON Server's latency boundary between 950 and 1,000 RPS. It confirmed four more services stay within their SLO up to the 1,000 RPS search ceiling, using 32 measured experiments.
- **Every journey that did not complete was explained.** In each case, the report named the failing step, its HTTP status and a response sample, with no need to open logs. Each one described real service behaviour or a test-definition mistake, not an ATLAS fault.
- **Broad API coverage:**
  - **Methods:** GET, POST, PUT, PATCH and DELETE.
  - **Auth:** none, Bearer tokens, HTTP basic auth, a token in the query string, a custom auth header (`xc-auth`) and JSON-RPC.
  - **Data passing:** ids saved and reused between steps; JSON and form-encoded bodies.
  - **Unique data:** per-journey records via `{{$id}}` and `{{$uuid}}`.

## The two sets

| | [Five lightweight services](yuanke-20261214/README.md) (Yuanke, 2026-12-14) | [Ten application services](saket-20261215/README.md) (Saket, 2026-12-15) |
|---|---|---|
| **Question** | How much load does each service take, and do simple request journeys work? | Do realistic multi-step journeys work against full applications on the deployed site? |
| **Services** | Podinfo, three echo servers, JSON Server | A shop, an observability platform, two vector databases, a search engine, a no-code database, a project board, a recipe manager, a notification server, a grammar checker |
| **Where** | Local Docker Compose, real agents and Harness, no cloud resources | The deployed site: Cloud Run frontend, GKE Coordinator and Harness, Kubernetes provisioning, k6 as Kubernetes Jobs |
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
| [Meilisearch](saket-20261215/README.md#meilisearch) | Search engine | application | — | 🔎 found that search ran before indexing finished |
| [LanguageTool](saket-20261215/README.md#languagetool) | Grammar checker | application | — | 🔎 found the sandbox size too small for its CPU needs |
| [NocoDB](saket-20261215/README.md#nocodb) | No-code database | application | — | 🔎 found the journey design didn't match its role model |
| [Kanboard](saket-20261215/README.md#kanboard-and-mealie) | Project board | application | — | ⏭ needs privileges the hardened sandbox withholds |
| [Mealie](saket-20261215/README.md#kanboard-and-mealie) | Recipe manager | application | — | ⏭ needs privileges the hardened sandbox withholds |

✅ passed · 🔎 ATLAS pinpointed a service behaviour or test-design issue at a specific step · ⏭ outside the hardened sandbox's supported images

**In total:** 15 services and 20 measured campaigns: 5 capacity searches and 15 journeys. 10 services passed their journeys outright, and every capacity search produced valid evidence.

## What the evaluations demonstrate

**The same pipeline runs locally and in the cloud.** ATLAS deployed 13 of the 15 container images it was given, measured them and cleaned up after itself, both in Docker Compose and in a Kubernetes namespace.

**Capacity results are evidence-based.** The capacity planner doubles the load and then bisects between a passing and a failing rate. For JSON Server it narrowed the boundary to 950–1,000 RPS. It reports a boundary only when it has a valid pass and a valid fail on either side, and otherwise reports a lower bound ("within SLO up to 1,000 RPS").

**Journeys find real behaviour in real applications.** Juice Shop's checkout and Grafana's queries are the slowest steps of their journeys, and Gotify's basic-auth calls are slower than its token calls. Each appears clearly in the per-step timings.

**Clear diagnoses save time.** When a journey did not complete, the report already contained the answer:

- Meilisearch's `index_not_found`.
- NocoDB's `ERR_FORBIDDEN … roles: No Access`.
- LanguageTool's 10 s timeouts.
- Podinfo returning 202 instead of the 200 the first journey expected.

The Podinfo and NocoDB cases were test-definition mistakes that the report made obvious at once.

**Security comes first in the cloud sandbox.** Targets on GKE run with every Linux capability dropped, no privilege escalation and a restricted seccomp profile. Two images that need root-level privileges at start-up were contained rather than run, as designed.

## Future work

Each item below comes directly from a service in these evaluations.

| Proposed improvement | Motivated by | Benefit |
|---|---|---|
| **Surface the container's own failure reason** (pod waiting reason and last log lines) when a target never becomes ready, and skip retries for a crash loop | Kanboard, Mealie | Start-up problems are explained in the report, as journey failures already are |
| **Optional, per-image start-up capabilities** (`CHOWN`, `SETUID`, `SETGID`), approved by an administrator, plus guidance in the user manual | Kanboard, Mealie | Common images that switch users at start-up can run on GKE without weakening the default sandbox |
| **A "repeat until" option for flow steps**, with a time limit | Meilisearch | Journeys over asynchronous APIs (task queues, indexing, background jobs) can wait for completion |
| **Target size and request timeout as flow settings**, within platform limits | LanguageTool, Grafana | Heavier services can be tested at a realistic size. Flow results then show sizing effects as clearly as capacity searches do. |
| **Shared accounts in flow templates** (sign in once, reuse across journeys) | NocoDB | Journeys fit applications where only the first account is an administrator |
| **Import a flow as JSON** | All ten application flows | Flows can be versioned, shared and re-run without retyping each step |
| **Capacity searches for the application set** | Ten application services | Adds load boundaries to the journey results for full applications |

## Reading the numbers

- **Capacity** comes only from Yuanke's searches. "Within SLO up to 1,000 RPS" means no SLO boundary was found below the search ceiling.
- **Journey latencies** are per-step k6 measurements inside a deliberately small sandbox. They are useful for comparing steps and services under the same conditions, not as production capacity.
- **Comparing the two sets:** they ran on different platforms (local Apple Silicon versus GKE), at different concurrency and memory, so their latencies should not be compared directly.
- **Evidence:** Yuanke's set includes raw k6 artifacts and reproduction inputs in its folder. Saket's set lists the campaign IDs, whose full reports are on the deployed site.
