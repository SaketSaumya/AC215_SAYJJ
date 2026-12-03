# Google sign-in: test results and production verification

**Date:** 2026-11-30 · **Commit:** `main` at `7a034f4` (PRs #25, #26, #27) · **Environment:** GKE `atlas-dev-cluster` (namespace `atlas`) behind the public Cloud Run frontend

ATLAS now requires Google sign-in. Previously the public site used development sign-in: whoever called the API could choose a user and an administrator role with the `X-Dev-User` and `X-Dev-Role` headers. Now:
- The coordinator verifies a Google ID token and keeps a server-side session in an `HttpOnly` cookie.
- An allow list on the cluster decides who may sign in.
- Administrators come from configuration, never from the request.

This report records the automated tests and the checks run against the live deployment. The raw outputs are in [`evidence/sign-in-20261130/`](evidence/sign-in-20261130/).

## Summary

| # | Check | Where | Result |
|---|---|---|---|
| 1 | Sign-in unit and integration tests (token verification, policy, guards, sessions) | local, PostgreSQL and in-memory store | ✅ **80 passed** |
| 2 | All four services ready on the new build, no stubs, `auth_mode: google` | GKE | ✅ |
| 3 | Database migrated to `0002_google_sign_in` before the coordinator switched mode | GKE PostgreSQL | ✅ |
| 4 | Every API route without a session returns `401 NOT_SIGNED_IN` | public site | ✅ |
| 5 | `X-Dev-User` / `X-Dev-Role: admin` no longer grant access | public site | ✅ 401 |
| 6 | Writes from another site, or without an `Origin`, are refused | public site | ✅ 403 `CROSS_SITE_REQUEST` |
| 7 | A forged token is refused | public site | ✅ 401 `INVALID_TOKEN` |
| 8 | End-to-end campaign as a signed-in service account | public site → GKE | ✅ **PASS**, FINISHED in 1 min 44 s |
| 9 | Sign-in from a real browser with a Brown Google Workspace account | public site | ✅ signed in; `hosted_domain = brown.edu` |
| 10 | The coordinator logs the real client address (`ATLAS_TRUSTED_PROXY_HOPS=2`) | coordinator log | ✅ matches the tester's public address |
| 11 | Public API documentation and privacy notice still served | public site | ✅ 200 |

Not yet verified on production: sign-in with a Harvard account, sign-in with a listed Gmail account, and administrator sign-in. See [Open items](#open-items).

## How sign-in works

```mermaid
sequenceDiagram
    participant B as Browser
    participant CR as Cloud Run (nginx)
    participant C as Coordinator (GKE)
    participant G as Google
    B->>CR: GET /api/v1/auth/config
    CR->>C: forwarded
    C-->>B: mode google, client ID
    B->>C: GET /api/v1/auth/nonce (via Cloud Run)
    C-->>B: nonce + __Host-atlas_nonce cookie
    B->>G: Sign in with Google (popup, nonce)
    G-->>B: signed ID token
    B->>C: POST /api/v1/auth/google {credential}, Origin checked
    C->>G: Google's public keys (cached)
    C->>C: verify signature, audience, issuer, expiry, nonce, verified email
    C->>C: allow list (address, or @domain against the hd claim), admin list
    C-->>B: user + __Host-atlas_session cookie (HttpOnly, Secure, SameSite=Lax)
    B->>C: later requests carry the cookie, never identity headers
```

Two separate gates decide who gets in:
1. **Google's consent screen** (project `atlas-513600`, published, External). It controls whether Google will show the sign-in screen to an account. ATLAS requests only `openid`, `email` and `profile`, so no Google verification is required.
2. **The coordinator's allow list** (`ATLAS_ALLOWED_SIGN_IN` in the `atlas-sign-in` ConfigMap). It controls whether an account gets a session. Workspace domains are matched against Google's signed `hd` claim, not the email suffix, so a look-alike Gmail address such as `someone.brown.edu@gmail.com` does not match `@brown.edu`. The list and the administrators live on the cluster, not in this repository.

## 1. Automated tests

```sh
ATLAS_TEST_POSTGRES_URL=postgresql+asyncpg://atlas:atlas@localhost:15432/atlas_test \
PYTHONPATH=shared/contracts:shared/persistence:src/harness-service:src/agents-service:src/coordinator-service \
src/coordinator-service/.venv/bin/python -m pytest -c /dev/null -o asyncio_mode=auto --rootdir=. --confcutdir=. \
  src/coordinator-service/tests/unit/test_auth_google.py src/coordinator-service/tests/unit/test_auth_guards.py \
  src/coordinator-service/tests/unit/test_auth_policy.py src/coordinator-service/tests/integration/test_sign_in.py -q
# 80 passed in 3.28s
```

The integration tests run against both the in-memory store and PostgreSQL, and a few are parametrized, so 43 test functions give 80 results.

| File | What it proves |
|---|---|
| `unit/test_auth_google.py` (8) | Valid tokens yield their claims, and Google's keys are fetched once and cached for their `max-age`. Refused: tokens for another client ID, from another issuer, expired, signed by another key, or malformed. Unreachable keys mean "sign-in unavailable", not "signed in". |
| `unit/test_auth_policy.py` (8) | Google vouches only for Gmail addresses, Workspace accounts (`hd`) and service accounts. Lists are case-insensitive, and domains match `hd` exactly. An address Google doesn't vouch for never becomes admin, and only listed service accounts count as service accounts. Google mode refuses to start without a client ID or public origins. |
| `unit/test_auth_guards.py` (7) | Writes need an `Origin` from `ATLAS_PUBLIC_ORIGINS`. Sign-in attempts are rate limited per client and overall. The client address trusts only the configured number of proxies. Session tokens are long and random, and only their hash is stored. |
| `integration/test_sign_in.py` (20) | The full HTTP flow with a stub Google verifier: the cookie is host-only and Secure, and sign-out ends the session. Every API route needs a session. The nonce must match this browser. The allow list and admin role are re-checked on every request. Development headers are ignored. Sessions end after 1 idle hour or 12 hours, and signing in again ends the previous one. An admin can sign a user out everywhere. Cross-site and Origin-less writes are refused. Service accounts sign in without a nonce only if listed. An email held by another account is refused. Development sign-in routes are off. |

The whole backend suite passed with 93.01% coverage when #24's CI steps ran on this branch combined with #25 and #26 (926 tests). The frontend sign-in screens were checked by type-checking, the frontend build, and manual sign-ins (sections 5 and 6).

## 2. Deployment

Rolled out by hand on 2026-11-30, in this order. Each step has to come before the next:

1. **Database migration.** A one-off Job ran the new coordinator image with `migrate` against the existing database secret. `alembic_version` moved from `0001_initial` to `0002_google_sign_in`, which adds `users.hosted_domain`, `user_sessions.last_seen_at` and an index. The change is additive, so the previous coordinator would also run on the new schema.
2. **`atlas-sign-in` ConfigMap.** The allow list, administrators and the smoke-test service account. The coordinator reads these keys with `configMapKeyRef`, so it doesn't start without them, and a missing list can't leave the site open.
3. **GKE.** The coordinator and harness patches from `infra/kubernetes/application/`, plus all four images built by Cloud Build from `7a034f4` and deployed by digest.
4. **Cloud Run.** `infra/cloud-run/deploy.sh` created revision `atlas-frontend-00006-g6h`, which runs nginx without the development identity headers.

| Service | Image digest |
|---|---|
| coordinator | `sha256:12de548d7a40…` |
| agents | `sha256:a4c9f713c001…` |
| harness | `sha256:04ecef0220e0…` |
| frontend (GKE and Cloud Run) | `sha256:dccda8f78296…` |

Full digests, readiness responses and the schema revision are in [`live-checks.txt`](evidence/sign-in-20261130/live-checks.txt). No campaign was active during the rollout (`GET /readyz/campaigns` → `{"active_campaigns": 0}`).

## 3. Readiness on GKE

| Service | Response |
|---|---|
| coordinator `/readyz` | `ready`, `stubbed_services: []`, `workflow: true`, **`auth_mode: google`** |
| agents `/readyz` | `ready`, all five agents `gemini` on Vertex AI (`gemini-3.5-flash-lite`), analysis history in MongoDB |
| harness `/readyz` | `ready`, Kubernetes executor and provisioning, runtime volume mounted, 0 active runs |

## 4. Public site: access is refused without a session

Run with `curl` against `https://atlas-frontend-137413154615.europe-west1.run.app`:

| Request | Response |
|---|---|
| `GET /api/v1/campaigns` | `401 NOT_SIGNED_IN` |
| `GET /api/v1/campaigns` with `X-Dev-User: dev-user` | `401 NOT_SIGNED_IN` |
| `GET /api/v1/admin/endpoints` with `X-Dev-User: admin`, `X-Dev-Role: admin` | `401 NOT_SIGNED_IN` |
| `POST /api/v1/auth/google` with `Origin: https://evil.example` | `403 CROSS_SITE_REQUEST` |
| `POST /api/v1/auth/google` without `Origin` | `403 CROSS_SITE_REQUEST` |
| `POST /api/v1/auth/google` from the public origin with a forged token | `401 INVALID_TOKEN` |
| `GET /`, `/readyz`, `/api/v1/auth/config`, `/privacy.html`, `/docs`, `/openapi.json` | `200` |

Before this release, sending `X-Dev-Role: admin` was enough to use the administrator routes.

## 5. End-to-end campaign as a signed-in service account

`scripts/smoke_public.py` signs in with a Google ID token minted for the `atlas-smoke` service account, which has no project roles and is listed in `ATLAS_SERVICE_SIGN_IN`. It sends the public `Origin` on every request, keeps the session cookie, and signs out at the end. It refuses to run against a deployment still in development mode.

```sh
ATLAS_SMOKE_ID_TOKEN=$(gcloud auth print-identity-token \
    --impersonate-service-account=atlas-smoke@atlas-513600.iam.gserviceaccount.com \
    --audiences=137413154615-7807oju6didm9jaf6j3dduh699pv2ks3.apps.googleusercontent.com --include-email) \
python3 scripts/smoke_public.py --base https://atlas-frontend-137413154615.europe-west1.run.app \
    --output docs/ms4/evidence/sign-in-20261130
```

| | |
|---|---|
| Campaign | `e7436290-6ee9-4aff-aa88-8cc7efbc06ec` (QuickPizza, pinned image) |
| Limits checked before approval | 10 RPS, 1 experiment, ≤ 20 s per experiment, ≤ 60 s total, $1 budget |
| Phases | PREPARING → EXECUTING → CLEANING_UP → EVALUATING → **FINISHED / DONE** |
| Duration | 20:35:01 → 20:36:45 UTC (1 min 44 s) |
| Result | `OBJECTIVE_REACHED`: 10.0 RPS achieved, p95 1.78 ms (SLO 300 ms), 0 errors in 100 requests, $0.985 of the budget left |

The request's title still says "2026-11-14": the script reuses the November request file. Files: `request.json`, `before-approval.json`, `created.json`, `campaign.json`, `experiments.json`, `events.json`, `history.json`, `deployments.json`, `report.json`, `readiness.json`.

## 6. Sign-in from a real browser

- **Brown Google Workspace account, production (2026-11-30 21:40 UTC).** A team member signed in through the public site using Google's popup.
  - The coordinator logged `signed in: … role=user`.
  - The new `users` row has `hosted_domain = brown.edu`. That confirms Google sends `hd=brown.edu` for Brown accounts, the value the `@brown.edu` entry matches, so every Brown Google account can sign in.
  - Brown's Workspace did not block the app.
  - The account is a regular user, as configured: only the two listed administrators get the admin role.
- **Gmail account, local coordinator with the real Google verifier (2026-11-29).** The listed administrator's Gmail account signed in and received `role=admin`. This exercised the real token verification before deployment.
- **Why the popup, not FedCM:** Google's newer FedCM button failed silently in an embedded Chromium browser (`NetworkError: Error retrieving a token`). The button therefore uses the popup (`use_fedcm_for_button: false`), which worked in every browser tried.

The redacted log lines and user rows are in [`sign-in-log.txt`](evidence/sign-in-20261130/sign-in-log.txt).

## 7. Client address behind two proxies

Cloud Run's front end appends the caller's address to `X-Forwarded-For`, then nginx appends its own peer. The client is therefore the second entry from the right, so the coordinator runs with `ATLAS_TRUSTED_PROXY_HOPS=2`. Both sign-ins were logged with `client=` equal to the tester's own public IPv6 address, as reported by `api64.ipify.org` from the same machine. The address is redacted in the evidence. Rate limiting and the security log therefore see real clients:
- with 1 hop, every client would look like Google's front end;
- with 3, a caller could choose its own address by writing the header.

## Open items

1. **Harvard.** `@g.harvard.edu`, `@college.harvard.edu` and `@harvard.edu` are allowed, because it isn't yet known which `hd` value Harvard accounts carry. One sign-in will show it in `users.hosted_domain`. If it's refused, the log shows `sign-in refused: SIGN_IN_NOT_ALLOWED` and the ConfigMap needs the right domain.
2. **Gmail and administrators on production.** The listed Gmail accounts haven't yet signed in on the public site.
3. **Campaigns from before this release** belong to the former development user. Accounts signed in with Google start with an empty list; administrators see every campaign.
4. **The CI/CD pipeline (PR #24)** swaps images only. Update after the recorded November 30 checks: its pre-deploy check now reads `/readyz/campaigns` and `/readyz/schema` through the Kubernetes Service proxy, requires Google auth and verifies the incoming migration heads. The schema-endpoint bootstrap is complete and CD is enabled; the first automatic deployment succeeded on December 3 after correcting the OIDC environment condition. Schema changes still need a reviewed migration before rollout. See [the CI/CD guide](../ci-cd.md).
