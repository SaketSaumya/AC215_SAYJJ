# Ten application services on the deployed site

Saket's evaluation runs ten open-source applications through the **deployed** ATLAS website: the public Cloud Run frontend, the Coordinator and Harness on GKE, the Kubernetes provisioning backend, and k6 running as Kubernetes Jobs. Every service is a single public container image with a built-in login or open sign-up and its own embedded storage, so ATLAS can deploy it with no environment variables. Each service gets one **user-flow** campaign: a multi-step journey that creates, reads and removes its own data.

The services were chosen to be harder than the echo and sample targets: a shop, an observability platform, two vector databases, a search engine, a no-code database, a project board, a recipe manager, a notification server and a grammar checker.

## Results

| Service | Image | Journey | Verdict |
|---|---|---|---|
| [OWASP Juice Shop](#owasp-juice-shop) | `bkimminich/juice-shop` | register → log in → search → add to basket → view basket → check out | ✅ PASS 15/15 |
| [Grafana](#grafana) | `grafana/grafana` | create data source → create dashboard → search → run query → delete both | ✅ PASS 15/15 |
| [Qdrant](#qdrant) | `qdrant/qdrant` | create collection → upsert points → vector search → filtered search → delete | ✅ PASS 15/15 |
| [Chroma](#chroma) | `chromadb/chroma` | create collection → add embeddings → nearest neighbours → count → delete | ✅ PASS 15/15 |
| [Gotify](#gotify) | `gotify/server` | create app → send message → list messages → delete message → delete app | ✅ PASS 15/15 |
| [Meilisearch](#meilisearch) | `getmeili/meilisearch` | create index → add documents → read task → search → delete index | ❌ FAIL 1/15: search before indexing finished |
| [NocoDB](#nocodb) | `nocodb/nocodb` | sign up → create base → create table → insert row → list rows | ❌ FAIL 1/15: later sign-ups have no permissions |
| [LanguageTool](#languagetool) | `erikvl87/languagetool` | list languages → check English → check German | ❌ FAIL 0/15: requests exceed 10 s |
| [Kanboard](#kanboard-and-mealie) | `kanboard/kanboard` | JSON-RPC: create project → create task → get task → close task → remove project | ⛔ not deployed: start-up needs Linux capabilities |
| [Mealie](#kanboard-and-mealie) | `hkotel/mealie` | form log-in → create recipe → get → update → delete | ⛔ not deployed: start-up needs Linux capabilities |

Five journeys passed. Three failed with a correct per-step diagnosis: one service behaviour (Meilisearch's queued indexing), one service limit (LanguageTool's CPU needs) and one test-definition error (NocoDB's role model). Two images never became ready because the Kubernetes sandbox drops all Linux capabilities.

## Conditions

- **Site:** the deployed ATLAS website on 2026-12-15, with Google sign-in. Targets are deployed into namespace `atlas-targets` on the GKE cluster in `us-east1`.
- **Target resources:** 0.5 vCPU and 1024 MiB per target (`ATLAS_SERVICE_CPU`, `ATLAS_SERVICE_MEMORY_MB`). User flows cannot change these.
- **Sandbox:** the target runs with `allowPrivilegeEscalation: false`, every Linux capability dropped and the `RuntimeDefault` seccomp profile.
- **Load:** 5 simulated users × 3 journeys = 15 journeys per service. A journey passes only if every step returns the expected status and passes its response checks. The flow passes at 100% of journeys. Each request times out after 10 s.
- **Unique data:** every journey names its records with `{{$uuid}}` so concurrent journeys never share a record.
- **Flows were written by hand** in the New Test flow editor. Juice Shop was first checked with **Try it once** (1 journey: PASS). The other services went straight to the full run.
- Latencies are k6 `http_req_duration` per step, measured from the k6 Job inside the cluster. They describe the 0.5 vCPU sandbox, not production capacity.

## Per-service results

Step tables show journeys that succeeded and failed at each step, then p50 / p95 latency in milliseconds.

### OWASP Juice Shop

Campaign `9126dc03` · ✅ PASS 15/15 · 1 min 43 s

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Register | POST `/api/Users/` (expects 201) | 15 | 0 | 503.5 / 894.5 |
| Log in, save `token` and `bid` | POST `/rest/user/login` | 15 | 0 | 305.9 / 464.6 |
| Search products, save `pid` | GET `/rest/products/search?q=apple` | 15 | 0 | 307.5 / 458.3 |
| Add to basket | POST `/api/BasketItems/` (Bearer token) | 15 | 0 | 410.3 / 806.5 |
| View basket | GET `/rest/basket/{{bid}}`, product present | 15 | 0 | 385.2 / 796.6 |
| Check out | POST `/rest/basket/{{bid}}/checkout`, `orderConfirmation` present | 15 | 0 | 945.8 / **3629.5** |

Checkout is the slowest step: it took 1.6 s for a single journey and reached a p95 of 3.6 s with 5 concurrent users. It also generates a PDF receipt. Juice Shop is deliberately vulnerable and was run only inside the sandbox.

### Grafana

Campaign `957169a2` · ✅ PASS 15/15 · 3 min 43 s · basic auth as the default `admin` user

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Create TestData data source, save `ds` | POST `/api/datasources` | 15 | 0 | 1217.3 / 4288.7 |
| Create dashboard, save `dash` | POST `/api/dashboards/db` | 15 | 0 | 636.5 / 1686.5 |
| Search dashboards | GET `/api/search?query=atlas-{{$uuid}}` | 15 | 0 | 1317.6 / 1699.9 |
| Run a query | POST `/api/ds/query`, 10 random-walk series | 15 | 0 | 1815.5 / **5244.0** |
| Delete dashboard | DELETE `/api/dashboards/uid/{{dash}}` | 15 | 0 | 757.1 / 1914.4 |
| Delete data source | DELETE `/api/datasources/uid/{{ds}}` | 15 | 0 | 591.3 / 2100.9 |

Every step passed, but 0.5 vCPU is clearly too little for Grafana at this concurrency. Even metadata calls take over half a second, and the query p95 is above 5 s. This is the slowest passing service in the set.

### Qdrant

Campaign `2827dfde` · ✅ PASS 15/15 · 1 min 45 s

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Create collection (4-d, cosine) | PUT `/collections/c-{{$uuid}}` | 15 | 0 | 212.6 / 516.7 |
| Upsert 6 points | PUT `/collections/c-{{$uuid}}/points?wait=true` | 15 | 0 | 46.2 / 91.9 |
| Vector search | POST `/collections/c-{{$uuid}}/points/query` | 15 | 0 | 28.2 / 120.6 |
| Filtered search, city equals London | POST `/collections/c-{{$uuid}}/points/query` | 15 | 0 | 27.4 / 121.6 |
| Delete collection | DELETE `/collections/c-{{$uuid}}` | 15 | 0 | 127.3 / 286.5 |

The fastest service in the set. Searches stay under 30 ms at p50, and only creating and deleting collections, which touch storage, are slower.

### Chroma

Campaign `c6fbaf5e` · ✅ PASS 15/15 · 1 min 26 s · API v2, default tenant and database

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Create collection, save `cid` | POST `…/collections` | 15 | 0 | 21.6 / 451.5 |
| Add 5 embeddings | POST `…/collections/{{cid}}/add` | 15 | 0 | 747.2 / 1493.8 |
| Nearest neighbours | POST `…/collections/{{cid}}/query` | 15 | 0 | 503.0 / 1264.0 |
| Count | GET `…/collections/{{cid}}/count` | 15 | 0 | 4.2 / 59.8 |
| Delete collection | DELETE `…/collections/c-{{$uuid}}` | 15 | 0 | 237.5 / 778.2 |

Chroma is the vector store most AC215 RAG projects use. Writes and queries are about 20× slower than Qdrant's on the same sandbox, while the count is instant.

### Gotify

Campaign `ea75ab02` · ✅ PASS 15/15 · 1 min 22 s · listens on port 80

| Step | Request | Auth | OK | Failed | p50 / p95 ms |
|---|---|---|---:|---:|---|
| Create application, save `apptoken` and `appid` | POST `/application` | admin basic | 15 | 0 | 691.3 / 889.7 |
| Send message, save `mid` | POST `/message?token={{apptoken}}` | app token | 15 | 0 | **181.1** / 493.6 |
| List app messages | GET `/application/{{appid}}/message` | admin basic | 15 | 0 | 602.0 / 702.8 |
| Delete message | DELETE `/message/{{mid}}` | admin basic | 15 | 0 | 694.1 / 1003.9 |
| Delete application | DELETE `/application/{{appid}}` | admin basic | 15 | 0 | 608.5 / 899.9 |

Every step that uses the admin's basic auth takes about 600–700 ms. The one step that uses an application token takes 181 ms, which is consistent with Gotify hashing the password on every basic-auth request. Port 80 was not a problem on GKE.

### Meilisearch

Campaign `42f43a10` · ❌ FAIL 1/15 · 1 min 16 s

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Create index (expects 202) | POST `/indexes` | 15 | 0 | 31.6 / 65.3 |
| Add 5 documents, save `task` (expects 202) | POST `/indexes/atlas-{{$uuid}}/documents` | 15 | 0 | 12.4 / 54.7 |
| Check indexing task | GET `/tasks/{{task}}` | 15 | 0 | 0.9 / 1.9 |
| Search "pizza" | POST `/indexes/atlas-{{$uuid}}/search` | 1 | **14** (HTTP 404 `index_not_found`) | 1.5 / 13.2 |
| Delete index (expects 202) | DELETE `/indexes/atlas-{{$uuid}}` | 1 | 0 | 40.6 / 40.6 |

Meilisearch accepts index creation and document writes as queued tasks (HTTP 202) and processes them later. In 14 of 15 journeys the search arrived before the index existed. ATLAS reported the right step and the exact error. A journey cannot wait for the task to finish, because flows have no "repeat until" step.

### NocoDB

Campaign `5f8a5c26` · ❌ FAIL 1/15 · 3 min 6 s

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Sign up, save `token` | POST `/api/v1/auth/user/signup` | 13 | 2 (no response within 10 s) | 3586.0 / **9895.7** |
| Create base, save `base` | POST `/api/v2/meta/bases` (`xc-auth`) | 1 | **12** (HTTP 403 `ERR_FORBIDDEN`, role "No Access") | 47.2 / 362.2 |
| Create table, save `tbl` | POST `/api/v2/meta/bases/{{base}}/tables` | 1 | 0 | 4051.8 |
| Insert row | POST `/api/v2/tables/{{tbl}}/records` | 1 | 0 | 796.1 |
| List rows | GET `/api/v2/tables/{{tbl}}/records` | 1 | 0 | 392.0 |

This was a test-definition error. In NocoDB, only the first account to sign up becomes the administrator, and later accounts get the "No Access" role. The one journey that got the administrator account completed every step. Sign-up itself is very slow at 0.5 vCPU (p95 9.9 s, 2 requests over 10 s). A corrected flow would sign in to one shared account instead of creating an account per journey.

### LanguageTool

Campaign `8f407e58` · ❌ FAIL 0/15 · 2 min 15 s · JVM started with `-Xms256m -Xmx512m`

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| List languages | GET `/v2/languages` | 10 | 5 (no response within 10 s) | 232.8 / 10000.8 |
| Check English | POST `/v2/check` (form-encoded) | 0 | 10 (no response within 10 s) | 10000.6 / 10001.1 |
| Check German | POST `/v2/check` (form-encoded) | not reached | | |

Grammar checking is CPU-bound. With 0.5 vCPU, five concurrent users and a cold JVM, no English check finished within k6's 10 s per-request limit. The test shows LanguageTool cannot serve this load at this size. Testing it properly needs more CPU, which a flow cannot request.

### Kanboard and Mealie

Kanboard campaign `7b44d9ec` and Mealie campaign `fde9a8b9` both ended **Campaign failed** after two deployment attempts, about 16 min 40 s each. ATLAS cleaned up both sandboxes.

Neither container became ready. The container logs (Cloud Logging, namespace `atlas-targets`) show why:

- **Kanboard:** php-fpm `failed to chown() the socket '/var/run/php-fpm.sock': Operation not permitted`, and nginx `mkdir() "/var/lib/nginx/tmp/client_body" failed (13: Permission denied)`.
- **Mealie:** `chown: changing ownership of '/app': Operation not permitted`, then `error: failed switching to "911": operation not permitted`.

Both images change file ownership and switch users when they start, which needs `CHOWN`, `SETUID` and `SETGID`. ATLAS's Kubernetes sandbox drops all capabilities by design, so these images cannot start there. They would start under local Docker Compose, which does not drop capabilities.

ATLAS's own message for both failures was `Kubernetes API operation failed (TimeoutError); inspect permissions/connectivity and clean up`. The real cause, a container crash loop, was only visible in the container logs.

## What this shows about ATLAS

| Observation | Evidence | Suggested change |
|---|---|---|
| Flows find real per-step behaviour in full applications, not only demo APIs | 5 complex services passed. The 3 flow failures each name the failing step, its status and a response sample. | none |
| A target that fails its readiness check is reported as a Kubernetes API timeout, and the deployment is retried even though the failure repeats every time | Kanboard, Mealie | Report the pod's waiting reason and the last container log lines, and do not retry a crash loop |
| Images that change file ownership or switch users at start-up cannot run in the Kubernetes sandbox | Kanboard, Mealie | Say this in the user manual. Optionally allow `CHOWN`, `SETUID` and `SETGID` for chosen images |
| Flows cannot wait for asynchronous work | Meilisearch | A step option to repeat until a check passes, with a time limit |
| A flow cannot choose target CPU or memory, and requests time out at a fixed 10 s | LanguageTool, Grafana, NocoDB sign-up | Expose target resources and the request timeout in the flow settings, within platform limits |
| The flow editor has no JSON import | 10 flows typed field by field | Paste or upload a flow as JSON, using the same JSON the editor already shows |
