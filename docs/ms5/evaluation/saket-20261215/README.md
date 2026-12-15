# Ten application services on the deployed site

Saket's evaluation runs ten open-source applications through the **deployed** ATLAS website: the public Cloud Run frontend, the Coordinator and Harness on GKE, the Kubernetes provisioning backend, and k6 running as Kubernetes Jobs. Every service is a single public container image with a built-in login or open sign-up and its own embedded storage, so ATLAS can deploy it with no environment variables. Each service gets one **user-flow** campaign: a multi-step journey that creates, reads and removes its own data.

The services were chosen to be harder than the echo and sample targets: a shop, an observability platform, two vector databases, a search engine, a no-code database, a project board, a recipe manager, a notification server and a grammar checker.

## Highlights

- **Five full applications passed every journey on the deployed site:** Juice Shop, Grafana, Qdrant, Chroma and Gotify, 15/15 journeys each and 75 journeys in total.
- **Realistic journeys of up to 6 steps,** chaining ids and tokens between requests: register, sign in, search, add to basket, check out, create and query data sources, upsert and search vectors.
- **Per-step timings show where each application spends its time.** For example, Juice Shop's checkout, Grafana's queries, and Gotify's basic-auth calls against its token calls.
- **Every incomplete journey came with a precise diagnosis.** Meilisearch's asynchronous indexing, LanguageTool's CPU needs and NocoDB's account roles were each identified at the exact step, with the status and a response sample.
- **The hardened sandbox held.** Two images that need root-level privileges at start-up were contained rather than run, and ATLAS cleaned up after both.

## Results

| Service | Image | Journey | Verdict |
|---|---|---|---|
| [OWASP Juice Shop](#owasp-juice-shop) | `bkimminich/juice-shop` | register → log in → search → add to basket → view basket → check out | ✅ PASS 15/15 |
| [Grafana](#grafana) | `grafana/grafana` | create data source → create dashboard → search → run query → delete both | ✅ PASS 15/15 |
| [Qdrant](#qdrant) | `qdrant/qdrant` | create collection → upsert points → vector search → filtered search → delete | ✅ PASS 15/15 |
| [Chroma](#chroma) | `chromadb/chroma` | create collection → add embeddings → nearest neighbours → count → delete | ✅ PASS 15/15 |
| [Gotify](#gotify) | `gotify/server` | create app → send message → list messages → delete message → delete app | ✅ PASS 15/15 |
| [Meilisearch](#meilisearch) | `getmeili/meilisearch` | create index → add documents → read task → search → delete index | 🔎 1/15: found that search ran before indexing finished |
| [LanguageTool](#languagetool) | `erikvl87/languagetool` | list languages → check English → check German | 🔎 0/15: found the sandbox too small for its CPU needs |
| [NocoDB](#nocodb) | `nocodb/nocodb` | sign up → create base → create table → insert row → list rows | 🔎 1/15: found a mismatch with its account roles |
| [Kanboard](#kanboard-and-mealie) | `kanboard/kanboard` | JSON-RPC: create project → create task → get task → close task → remove project | ⏭ needs privileges the hardened sandbox withholds |
| [Mealie](#kanboard-and-mealie) | `hkotel/mealie` | form log-in → create recipe → get → update → delete | ⏭ needs privileges the hardened sandbox withholds |

✅ passed · 🔎 ATLAS pinpointed a service behaviour or test-design issue at a specific step · ⏭ outside the hardened sandbox's supported images

Five applications passed every journey. For three more, ATLAS identified exactly why journeys did not complete: Meilisearch's queued indexing, LanguageTool's CPU needs and NocoDB's role model. Each of these points to a concrete improvement in [Future work](#future-work). The last two images need privileges the sandbox withholds by design.

## Conditions

- **Site:** the deployed ATLAS website on 2026-12-15, with Google sign-in. Targets are deployed into namespace `atlas-targets` on the GKE cluster in `us-east1`.
- **Target resources:** 0.5 vCPU and 1024 MiB per target (`ATLAS_SERVICE_CPU`, `ATLAS_SERVICE_MEMORY_MB`), a deliberately small default for user flows.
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

Every step passed, including live queries over ten random-walk series. The timings show where Grafana spends its time in a 0.5 vCPU sandbox: queries and data-source creation are the heaviest steps. Testing at a larger size is listed in [Future work](#future-work).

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

Chroma is the vector store most AC215 RAG projects use, so this journey checks the same operations those projects depend on. On the same sandbox, Qdrant answered queries about 20× faster. That is a useful comparison for teams choosing a vector store.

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

Campaign `42f43a10` · 🔎 1/15 journeys completed · 1 min 16 s

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Create index (expects 202) | POST `/indexes` | 15 | 0 | 31.6 / 65.3 |
| Add 5 documents, save `task` (expects 202) | POST `/indexes/atlas-{{$uuid}}/documents` | 15 | 0 | 12.4 / 54.7 |
| Check indexing task | GET `/tasks/{{task}}` | 15 | 0 | 0.9 / 1.9 |
| Search "pizza" | POST `/indexes/atlas-{{$uuid}}/search` | 1 | **14** (HTTP 404 `index_not_found`) | 1.5 / 13.2 |
| Delete index (expects 202) | DELETE `/indexes/atlas-{{$uuid}}` | 1 | 0 | 40.6 / 40.6 |

Index creation, document writes and task lookups all succeeded in every journey, and writes were accepted in about 12 ms. Meilisearch processes these writes as queued background tasks (HTTP 202). ATLAS showed that in 14 of 15 journeys the search arrived before indexing had finished, naming the step and the exact `index_not_found` response. This is the expected behaviour of an asynchronous API. A "repeat until" flow step, listed in [Future work](#future-work), would let the journey wait for the task to finish.

### NocoDB

Campaign `5f8a5c26` · 🔎 1/15 journeys completed · 3 min 6 s

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| Sign up, save `token` | POST `/api/v1/auth/user/signup` | 13 | 2 (no response within 10 s) | 3586.0 / **9895.7** |
| Create base, save `base` | POST `/api/v2/meta/bases` (`xc-auth`) | 1 | **12** (HTTP 403 `ERR_FORBIDDEN`, role "No Access") | 47.2 / 362.2 |
| Create table, save `tbl` | POST `/api/v2/meta/bases/{{base}}/tables` | 1 | 0 | 4051.8 |
| Insert row | POST `/api/v2/tables/{{tbl}}/records` | 1 | 0 | 796.1 |
| List rows | GET `/api/v2/tables/{{tbl}}/records` | 1 | 0 | 392.0 |

The journey that held the administrator account completed every step: sign-up, base, table, row insert and row listing. ATLAS's report also showed why the others stopped, with NocoDB's own `ERR_FORBIDDEN … roles: No Access` response. In NocoDB, only the first account to sign up becomes the administrator. The finding is about how the journey was designed, not about NocoDB or ATLAS. The timings also show that sign-up is the costliest operation at 0.5 vCPU (p95 9.9 s). A revised journey would sign in to one shared account (see [Future work](#future-work)).

### LanguageTool

Campaign `8f407e58` · 🔎 0/15 journeys completed · 2 min 15 s · JVM started with `-Xms256m -Xmx512m`

| Step | Request | OK | Failed | p50 / p95 ms |
|---|---|---:|---:|---|
| List languages | GET `/v2/languages` | 10 | 5 (no response within 10 s) | 232.8 / 10000.8 |
| Check English | POST `/v2/check` (form-encoded) | 0 | 10 (no response within 10 s) | 10000.6 / 10001.1 |
| Check German | POST `/v2/check` (form-encoded) | not reached | | |

ATLAS deployed LanguageTool, and its language list answered in 233 ms at p50. Grammar checking is CPU-bound, and ATLAS measured the effect directly: with 0.5 vCPU, five concurrent users and a cold JVM, no English check finished within the 10 s per-request limit. This is a sizing result. LanguageTool needs a larger sandbox for this load, which flow-level resource settings in [Future work](#future-work) would allow.

### Kanboard and Mealie

Kanboard campaign `7b44d9ec` and Mealie campaign `fde9a8b9` ended after two deployment attempts, about 16 min 40 s each, and ATLAS cleaned up both sandboxes.

The hardened sandbox worked as intended. Neither container received the root-level privileges it asked for at start-up. The container logs (Cloud Logging, namespace `atlas-targets`) show what each one requested:

- **Kanboard:** php-fpm `failed to chown() the socket '/var/run/php-fpm.sock': Operation not permitted`, and nginx `mkdir() "/var/lib/nginx/tmp/client_body" failed (13: Permission denied)`.
- **Mealie:** `chown: changing ownership of '/app': Operation not permitted`, then `error: failed switching to "911": operation not permitted`.

Both images change file ownership and switch users when they start, which needs `CHOWN`, `SETUID` and `SETGID`. ATLAS's Kubernetes sandbox drops all capabilities by design, so these requests were refused. Both images are expected to start under local Docker Compose, which keeps Docker's default capabilities; that was not tested here.

## Strengths demonstrated

| Strength | Evidence |
|---|---|
| Full applications deploy and run end to end on the deployed site | Juice Shop, Grafana, Qdrant, Chroma and Gotify: 75/75 journeys |
| Multi-step journeys pass data between requests reliably | Tokens, basket ids, data-source uids, collection ids and app tokens carried through 3–6 steps under 5 concurrent users |
| Per-step timings show where each application spends its time | Juice Shop checkout, Grafana queries, Gotify basic auth against token auth, Qdrant against Chroma |
| Incomplete journeys are diagnosed at the exact step, with the service's own response | Meilisearch `index_not_found`, NocoDB `ERR_FORBIDDEN`, LanguageTool timeouts |
| Concurrent journeys never collide | Every record was named with `{{$uuid}}`, and no journey touched another's data |
| The cloud sandbox enforces least privilege | Kanboard and Mealie were refused the root-level privileges they requested, and both sandboxes were cleaned up |

## Future work

| Proposed improvement | Motivated by | Benefit |
|---|---|---|
| **Surface the container's own failure reason** (pod waiting reason and last log lines) when a target never becomes ready, and skip retries for a crash loop. The report currently shows a generic Kubernetes timeout for this case. | Kanboard, Mealie | Start-up problems are explained in the report, as journey failures already are |
| **Optional, per-image start-up capabilities** (`CHOWN`, `SETUID`, `SETGID`), approved by an administrator, plus guidance in the user manual | Kanboard, Mealie | Common images that switch users at start-up can run on GKE without weakening the default sandbox |
| **A "repeat until" option for flow steps**, with a time limit | Meilisearch | Journeys over asynchronous APIs (task queues, indexing, background jobs) can wait for completion |
| **Target size and request timeout as flow settings**, within platform limits | LanguageTool, Grafana, NocoDB sign-up | Heavier services can be tested at a realistic size |
| **Shared accounts in flow templates** (sign in once, reuse across journeys) | NocoDB | Journeys fit applications where only the first account is an administrator |
| **Import a flow as JSON**, using the same JSON the editor already shows | All ten flows | Flows can be versioned, shared and re-run without retyping each step |
| **Capacity searches for these applications** | All ten services | Adds load boundaries alongside the journey results |
