# User flows on five real services: test results and system performance

**Date:** 2026-11-25 · **Branch:** `saumya/user-flows` · **Stack:** local Docker Compose (`./scripts/start_local.sh`)

> **Update:** findings [1](#1-secrets-used-in-a-url-reached-k6s-raw-metrics-file--fixed) and [2](#2-shared-ids-made-concurrent-journeys-collide-petstore--fixed-exposing-a-petstore-bug) are fixed and re-tested. See the two Petstore re-runs at the end of the summary table.

Five independent, publicly available services were deployed by ATLAS and checked with the new **user flow** feature (objective `flow_verification`). Each flow was submitted through the public API behind the frontend proxy, in the same shape the New Test form sends. It was then validated, approved, and run end to end: provisioning, k6, evidence, report.

## Summary

| # | Service | Source | Journey | Run size | Result |
|---|---|---|---|---|---|
| 1 | **QuickPizza** (Grafana demo app) | Container image | Log in → recommendation → rate → see ratings (4 steps) | 5 users × 10 | ✅ **PASS** 50/50 |
| 2 | **Swagger Petstore v3** | Container image (amd64, emulated) | Log in → add pet → view → browse → order → check order → cancel (7 steps) | 1 user × 10 | ✅ **PASS** 10/10 |
| 2b | Swagger Petstore v3 | same | same | 5 users × 10 | ❌ **FAIL** 31/50, breaks at step 5 (see [finding 2](#2-shared-ids-made-concurrent-journeys-collide-petstore--fixed-exposing-a-petstore-bug)) |
| 3 | **Restful-Booker** (API-testing practice app) | Container image (amd64, emulated, pre-pulled) | Sign in → create booking → view → change → cancel → confirm gone (6 steps) | 5 users × 10 | ✅ **PASS** 50/50 |
| 4 | **go-httpbin** | Container image | Get order id → submit order → basic-auth sign-in → expected 503 → slow call under 1.5 s (5 steps) | 10 users × 10 | ✅ **PASS** 100/100 |
| 5 | **traefik/whoami** | **Git repository** (`v1.11.0`, built by ATLAS) | Who am I → mark unhealthy → health fails → mark healthy → health passes (5 steps) | 1 user × 10 | ✅ **PASS** 10/10 |
| 1b | QuickPizza, at scale | Container image | same as 1 | **50 users × 20** | ✅ **PASS** 1000/1000 |
| 2c | Swagger Petstore v3, **after the fixes** (`{{$id}}` ids) | Container image (amd64, emulated) | same as 2, unique ids per journey | 1 user × 10 | ✅ **PASS** 10/10 |
| 2d | Swagger Petstore v3, **after the fixes** | same | same | 5 users × 10 | ❌ **FAIL** 4/50. The id collisions are gone; what remains is a concurrency bug in Petstore itself ([finding 2](#2-shared-ids-made-concurrent-journeys-collide-petstore--fixed-exposing-a-petstore-bug)) |

All nine campaigns ran to **FINISHED**, and every flow produced a per-step result. Both FAILs are correct detections of real problems, not ATLAS errors. Together the flows covered:
- **Sources:** two (container image and Git repository).
- **Methods:** five (GET, POST, PATCH, DELETE, plus a JSON-number body).
- **Ways of passing a login:** token header, cookie, basic auth, and a URL query.
- **Values passed between steps:** ids (numbers and strings), tokens and UUIDs.
- **Expectations beyond 2xx:** expected 404 and 503 statuses, latency limits, and response checks (`equals`, `not_empty`, `exists`).

## Environment

| Item | Value |
|---|---|
| Host | Apple M4 Pro, 14 cores, 24 GB RAM; Docker Desktop 28.4 (14 vCPU, 7.7 GB for containers) |
| ATLAS containers | frontend 77 MB, coordinator 484 MB, agents 548 MB, harness 750 MB images; Postgres 16, Mongo 7; k6 1.0.0 |
| Agents | request understanding: Gemini (not called: flows carry no description); planning: rules (skipped for flows); **provisioning: Gemini `gemini-3.1-flash-lite` (free tier)**; analysis: rules (skipped for flows) |
| Load generator | one k6 container per run on the `atlas-local` network; one run at a time (`max_concurrent_runs = 1`) |

## Per-service results

Latencies are k6's per-step `http_req_duration` from inside the Docker network: p50 / p95 in milliseconds.

### 1. QuickPizza: rate a recommended pizza ✅

Steps: log in with a **secret** password and save `token`; get a recommendation (`Authorization: token {{token}}`) and save `pizza_id`; rate it (the id is passed as a JSON number, and 201 is expected); see the ratings (they must not be empty, within 2 s).

| Step | 5 × 10 (50 journeys) | 50 × 20 (1000 journeys) |
|---|---|---|
| Log in | 50 ok · 0.3 / 1.1 | 1000 ok · 2.7 / 90.7 |
| Get a recommendation | 50 ok · 57.2 / 100.7 | 1000 ok · **313.6 / 593.1** |
| Rate it | 50 ok · 0.5 / 1.5 | 1000 ok · 17.0 / 203.3 |
| See my ratings | 50 ok · 0.4 / 1.2 | 1000 ok · 9.1 / 114.1 |

The recommendation endpoint is the slowest step, and it is the one that degrades under 50 concurrent users: p50 rises from 57 ms to 314 ms, and p95 stays under 600 ms. The 2 s latency check on step 4 never tripped.

### 2. Swagger Petstore v3: adopt a pet ✅ at 1 user, ❌ at 5 users

Steps:
1. Log in, with the password in the **query string** (a secret input).
2. Add pet `90001` and save `pet_id`.
3. View it (name equals `atlas-dog`).
4. Browse available pets (`$[0].id` exists).
5. Place order `7001` for `{{pet_id}}` and save `order_id`.
6. Check the order (`petId` equals 90001).
7. Cancel it.

| Step | 1 × 10 | 5 × 10 |
|---|---|---|
| 1. Log in | 10 ok · 2.8 / 263.6 | 50 ok · 88.9 / 825.8 |
| 2. Add a pet | 10 ok · 2.8 / 261.5 | 50 ok · 97.4 / 801.7 |
| 3. View the pet | 10 ok · 2.9 / 10.5 | 50 ok · 89.2 / 403.8 |
| 4. Browse available pets | 10 ok · 2.2 / 10.5 | 50 ok · 90.1 / 307.3 |
| 5. Place an order | 10 ok · 2.4 / 86.1 | 44 ok, **6 × HTTP 500** · 91.5 / 1000.2 |
| 6. Check the order | 10 ok · 2.3 / 70.8 | 31 ok, **13 × HTTP 404 "Order not found"** · 19.9 / 189.2 |
| 7. Cancel the order | 10 ok · 1.5 / 92.8 | 31 ok · 90.4 / 307.6 |

The 5-user verdict: *"31/50 journeys completed. The journey breaks at step 5 (Place an order): HTTP 500 (expected 200) in 6 journey(s)."* The sample response kept with it reads `{"code":500,"message":"There was an error processing your request…"}`. The service runs under amd64 emulation, so the first requests of each user are slow (p95 of 260–830 ms).

### 3. Restful-Booker: book, change and cancel a stay ✅

Steps: sign in with a **secret** admin password and save `token`; create a booking and save `booking_id`; view it (first name equals `Ada`); change it with a `Cookie: token={{token}}` header (`additionalneeds` equals `Late checkout`); cancel it (the service returns **201** for a delete, which is expected here); confirm it is gone (**404** expected).

| Step | 5 × 10 (50 journeys) |
|---|---|
| Sign in | 50 ok · 1.6 / 36.2 |
| Create a booking | 50 ok · 1.5 / 68.5 |
| View the booking | 50 ok · 2.6 / 71.0 |
| Change the booking | 50 ok · 1.5 / 67.6 |
| Cancel the booking | 50 ok · 1.2 / 64.2 |
| Booking is gone | 50 ok · 2.4 / 78.6 |

Every user gets a server-assigned booking id, so concurrent journeys do not interfere, unlike Petstore.

### 4. go-httpbin: authenticated order echo ✅

Steps:
1. `GET /uuid`, saving `order`.
2. `POST /anything/orders/{{order}}` (the echoed `item` equals `milk`, `qty` equals `2`, `method` equals `POST`).
3. Basic-auth sign-in with a **secret** credential (`authorized` equals `true`).
4. `GET /status/503`, **expecting 503**.
5. `GET /delay/1`, which must take **under 1.5 s**.

| Step | 10 × 10 (100 journeys) |
|---|---|
| Get an order id | 100 ok · 0.9 / 1.7 |
| Submit the order | 100 ok · 0.8 / 2.4 |
| Sign in (basic auth) | 100 ok · 0.6 / 2.2 |
| Payment provider down (expected 503) | 100 ok · 0.4 / 1.1 |
| Slow receipt under 1.5 s | 100 ok · 1002.2 / 1006.7 |

The flow shows that expecting a failure status and checking latency both work. The 1-second delay was measured precisely, at 1002–1007 ms.

### 5. traefik/whoami, built from GitHub: flip the health check ✅

Source: `https://github.com/traefik/whoami` at tag `v1.11.0`, which ATLAS cloned and built (Buildx) before deploying.

Steps: `GET /api` (`hostname` not empty); `POST /health` with the JSON number `500`; `GET /health` **expects 500**; `POST /health 200`; `GET /health` expects 200.

| Step | 1 × 10 |
|---|---|
| Who am I | 10 ok · 0.3 / 1.6 |
| Mark unhealthy | 10 ok · 0.2 / 0.3 |
| Health now fails | 10 ok · 0.1 / 0.6 |
| Mark healthy | 10 ok · 0.1 / 2.0 |
| Health passes again | 10 ok · 0.1 / 0.6 |

The health status is shared by the whole service, so this flow is only meaningful with one user. With several users, journeys would legitimately see each other's health changes.

## Findings

### 1. Secrets used in a URL reached k6's raw metrics file ✅ fixed
The Petstore flow puts its secret password in the query string (`?password={{password}}`). ATLAS kept it out of all API responses, the report and the stored script. However, k6 records each request's full URL as a `url` tag in its raw metrics, so the value turned up in the run's `metrics.json.gz`: 450 lines in the 5-user run and 90 in the 1-user run.

**Fix:**
- The flow script now sets k6's `systemTags` without `url` and `error`, since both can carry a filled-in value.
- Each request is tagged `name: <path template>`, so per-request metrics still identify the endpoint without its values.

**Re-test** (Petstore 5×10): the raw metrics contain **0** `url` tags and **0** occurrences of the secret, and so do `stdout.log` and `stderr.log`. A request is now recorded as, for example, `"name":"/api/v3/store/order","status":"200","step":"4"`. A unit test checks the script's `systemTags` and request naming.

### 2. Shared ids made concurrent journeys collide (Petstore) ✅ fixed, exposing a Petstore bug
Petstore requires the client to choose pet and order ids, and a flow could not generate unique values, so every user created and cancelled the same order `7001`. With 5 users, 13 journeys got **404 "Order not found"**, because another user had cancelled the shared order, and 6 got **HTTP 500**.

**Fix: built-in variables for every journey:**
- `{{$id}}`: an integer unique to the journey within the run. It is offset by a run-specific base, so ids rarely repeat across runs.
- `{{$uuid}}`: a random UUID.
- `{{$user}}` and `{{$journey}}`: the user's and the journey's numbers.

The validator and the form both accept them and name unknown ones (e.g. `{{$random}}`). In the editor they appear as clickable chips. The Petstore flow now uses `{{$id}}` for both the pet and the order.

**Re-test:**

| Step | 5 × 10, shared ids (before) | 5 × 10, `{{$id}}` (after) |
|---|---|---|
| 1–4. Log in, add, view, browse | 50 ok | 50 ok |
| 5. Place an order | 44 ok, 6 × HTTP 500 | 4 ok, **46 × HTTP 500** |
| 6. Check the order | 31 ok, **13 × 404 "Order not found"** | 4 ok, **0 × 404** |
| 7. Cancel the order | 31 ok | 0 ok, 4 × HTTP 500 |

With 1 user, the `{{$id}}` flow passes 10/10. The collisions (404s) are gone. The HTTP 500s that remain are a **concurrency bug in Petstore itself**, reproduced without ATLAS: 8 threads each adding a pet and ordering it at the same time produced `java.util.ConcurrentModificationException` at `io.swagger.petstore.data.OrderData.addOrder(OrderData.java:59)`. Petstore's in-memory order list is not safe for concurrent writes. With unique ids every journey writes a new order, so more journeys hit it. In ATLAS the sandbox's CPU limit and amd64 emulation make the race far more likely than in a direct test on the host (46/50 against 1/50). This is the kind of defect the feature is meant to find.

### 3. Most of the time before the run is the provisioning agent's Gemini call
The provisioning agent asks Gemini for each deployment's Compose file, and that call dominated the time from approval to a ready service:

| Run | Gemini call (round start → manifests) | Deploy and readiness | Approval → service ready |
|---|---|---|---|
| QuickPizza 5×10 | **24.6 s** | 2.5 s | 27.5 s |
| Petstore 5×10 | 1.9 s | **17.9 s** (Java under emulation) | 19.9 s |
| Restful-Booker | 4.8 s | 7.1 s | 12.2 s |
| go-httpbin | 4.9 s | 2.5 s | 7.6 s |
| whoami (Git) | **11.3 s** | 8.9 s (clone + Buildx build + readiness) | 20.5 s |
| QuickPizza 50×20 | 2.7 s | 2.6 s | 5.7 s |

The Gemini call varied between 1.9 and 24.6 s, and one call in this session got an HTTP 503 from Gemini and succeeded on retry. The two Petstore re-runs took 62–84 s from approval to a ready service, all of it Gemini plus Java start-up under emulation, which shows how much this step can vary. A flow campaign needs no model otherwise, so using the rule-based Compose template (`ATLAS_PROVISIONING=template`) for known images would bring every run to about 5–10 s from approval to service ready.

### 4. amd64-only images need a manual pre-pull on Apple Silicon
`swaggerapi/petstore3` (a single amd64 manifest) was pulled automatically and ran under emulation. `mwinteringham/restfulbooker`, however, publishes a multi-platform list that contains only amd64, so Docker on arm64 refuses it unless the platform is named. It ran only after `docker pull --platform linux/amd64 …`. ATLAS could retry a pull with an explicit platform, or the Request Validator could warn when an image has no build for the host's architecture.

### 5. Restful-Booker adds 10 s to cleanup
For Restful-Booker, the time from the end of the run to the report was 10.5 s, against about 0.5 s for the other services. Its Node process does not stop when Docker asks it to, so Docker waits for its default 10 s before killing it. This is a property of the image, not of ATLAS. A shorter stop timeout for sandboxes would hide it.

### 6. Small runs report about 3 s of run time whatever their length
Small runs all show `k6_run ≈ 3.0 s`: run start and finish are detected by the coordinator's polling (`run_poll_seconds`), so short runs round up to the poll interval. For the 1000-journey run the measured window was 12.1 s, which includes starting the k6 container.

## System performance right now

### End-to-end campaign timings (seconds)

| Run | Request → ready for approval | Approval → service ready | k6 run | Run → report | **Approval → report** | Wall clock |
|---|---|---|---|---|---|---|
| QuickPizza 5×10 | 0.42 | 27.47 | 3.04 | 0.40 | **30.9** | 35.0 |
| Petstore 1×10 | 0.29 | 21.10 | 3.03 | 0.60 | **24.8** | 29.3 |
| Petstore 5×10 | 0.15 | 19.89 | 9.09 | 0.66 | **29.7** | 31.3 |
| Restful-Booker 5×10 | 0.32 | 12.23 | 3.03 | 10.49 | **25.8** | 27.6 |
| go-httpbin 10×10 | 0.27 | 7.59 | 12.12 | 0.43 | **20.2** | 23.3 |
| whoami (Git) 1×10 | 0.34 | 20.52 | 3.03 | 0.48 | **24.1** | 25.5 |
| QuickPizza 50×20 | 0.43 | 5.67 | 12.09 | 0.59 | **18.4** | 21.2 |

- **Validation is fast:** request understanding plus validation take 0.15–0.43 s, since flows skip the language model.
- **Processing is fast:** evidence, stop decision and report are ready within about 0.5 s of the run ending, except Restful-Booker ([finding 5](#5-restful-booker-adds-10-s-to-cleanup)).
- **Throughput:** the 1000-journey run completed 4,000 requests in a 12.1 s window, which includes starting the k6 container. That is at least **83 journeys/s (330 requests/s)** from a single k6 container (1 vCPU, 512 MB), with every journey passing.

### Public API latency (through the frontend proxy, 50 requests after warm-up, idle system)

| Endpoint | p50 | p95 |
|---|---|---|
| `GET /api/v1/campaigns` (list, 20 campaigns) | 16.2 ms | 41.2 ms |
| `GET /api/v1/campaigns/{id}` (detail, secrets masked) | 3.7 ms | 4.5 ms |
| `GET /api/v1/campaigns/{id}/report` | 2.7 ms | 3.5 ms |
| `GET /api/v1/campaigns/{id}/events` | 3.5 ms | 4.0 ms |
| `GET /api/v1/targets/endpoints` (coordinator → harness) | 2.1 ms | 2.8 ms |
| `GET /healthz` (coordinator, direct) | 1.0 ms | 1.3 ms |

### Resource use

| Container | Idle (CPU / memory) | Peak during these runs |
|---|---|---|
| coordinator | 1.7% / 116 MiB | 13% / 146 MiB |
| harness | 0.2% / 83 MiB | 37% / 107 MiB (while building whoami) |
| agents | 0.1% / 123 MiB | 7% / 123 MiB |
| frontend (nginx) | 0% / 12 MiB | — |
| Postgres | 0.5% / 80 MiB | — |
| MongoDB | 0.5% / 366 MiB | — |
| k6 (per run, 1 vCPU / 512 MB cap) | — | 16% / 40 MiB at 50 users |

The ATLAS stack uses about **780 MiB at idle**. Even the 50-user run kept every ATLAS container below 40% of one core.

### Test suites (same tree)

| Suite | Result |
|---|---|
| Backend (contracts, harness, coordinator unit + integration, in-memory and PostgreSQL/MongoDB) | 565 passed, 2 skipped, about 35 s (after the fixes) |
| Agents | 165 passed, about 1.3 s |
| Frontend (typecheck + `node:test`) | typecheck clean, 11 passed |

## Secret handling, checked on every run

- **The campaign detail response** (`GET /campaigns/{id}`) contained no secret input value in any of the seven runs.
- **The stored k6 scripts** contained no secret values (checked across the latest 8 run directories).
- **Raw metrics:** a secret placed in a URL reached k6's raw metrics before [the fix](#1-secrets-used-in-a-url-reached-k6s-raw-metrics-file--fixed); after it, the metrics and logs contain none.

## Reproducing

The flow definitions and the driver are standalone scripts (not in the repository). Each case is posted to `POST /api/v1/campaigns` with `{"intent": "", "spec": {"target": …, "specs": [{"objective": {"type": "flow_verification"}, "workload": …, "flow": …, "constraints": …}]}}`, the same shape the New Test form sends. The driver then approves the campaign, follows it to the end, and reads `/report`, `/events` and `docker stats`. Restful-Booker needs `docker pull --platform linux/amd64 mwinteringham/restfulbooker:latest` first.

| Run | Campaign id |
|---|---|
| QuickPizza 5×10 | `e0a3f8a8` |
| Petstore 1×10 / 5×10 | `89a77fa5` / `9896768d` |
| Petstore after the fixes, 1×10 / 5×10 | `e74d2a0d` / `109c1d36` |
| Restful-Booker | `452d17dc` |
| go-httpbin | `669d6c1c` |
| whoami (Git) | `7ec269e6` |
| QuickPizza 50×20 | `236fdc91` |
