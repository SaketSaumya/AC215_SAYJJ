"""Google sign-in through the API (ATLAS_AUTH_MODE=google), on the memory store and on PostgreSQL.

A fake verifier stands in for Google: the "token" is the claims as JSON, so these tests cover what ATLAS does with a
verified token (nonce, allow and admin lists, sessions, expiry, cross-site refusal). Signature checks against real
keys are in tests/unit/test_auth_google.py.
"""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from atlas_coordinator.api.app import create_app
from atlas_coordinator.auth.google import GoogleClaims, InvalidToken, SignInUnavailable
from atlas_coordinator.auth.policy import AccessPolicy
from atlas_coordinator.auth.sessions import NONCE_COOKIE, SESSION_COOKIE
from atlas_coordinator.config import Settings

ORIGIN = "https://atlas.test"
CLIENT_ID = "atlas-test.apps.googleusercontent.com"
SMOKE = "smoke@atlas-513600.iam.gserviceaccount.com"
ADMIN_ROUTE = "/api/v1/admin/kill-switch"


class FakeGoogle:
    unavailable = False

    async def verify(self, credential: str) -> GoogleClaims:
        if self.unavailable:
            raise SignInUnavailable("keys unreachable")
        try:
            return GoogleClaims.from_payload(json.loads(credential))
        except ValueError as exc:
            raise InvalidToken("not a test token") from exc


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def settings(settings: Settings, backend: str) -> Settings:  # backend: pytest 8.4 loses its params otherwise
    """The shared settings (memory or database), in google mode."""
    return settings.model_copy(update={
        "auth_mode": "google", "google_client_id": CLIENT_ID, "public_origins": ORIGIN,
        "admin_emails": "admin@gmail.com,@staff.example.edu", "service_sign_in": SMOKE,
    })


@pytest.fixture
def google(app) -> FakeGoogle:
    fake = FakeGoogle()
    app.state.sign_in.verifier = fake
    return fake


@pytest.fixture
def clock(app) -> Clock:
    clock = Clock()
    app.state.sign_in.clock = clock
    return clock


def browser(app) -> httpx.AsyncClient:
    """A client on the UI's origin, like the browser; https so the Secure cookies come back."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN})


@pytest.fixture
async def client(app, google, clock):
    async with browser(app) as http:
        yield http


async def sign_in(client, email="someone@gmail.com", sub=None, *, nonce=True, **claims) -> httpx.Response:
    payload = {"sub": sub or email, "email": email, "email_verified": True, **claims}
    if nonce:
        payload["nonce"] = (await client.get("/api/v1/auth/nonce")).json()["nonce"]
    return await client.post("/api/v1/auth/google", json={"credential": json.dumps(payload)})


def error(response) -> str:
    return response.json()["error"]["code"]


async def test_config_and_readiness_report_google_mode(client):
    assert (await client.get("/api/v1/auth/config")).json() == {"mode": "google", "google_client_id": CLIENT_ID}
    assert (await client.get("/readyz")).json()["auth_mode"] == "google"
    # deployment checks read the active-campaign count without a session (scripts/ci/deploy_gke.sh)
    assert (await client.get("/readyz/campaigns")).json() == {"active_campaigns": 0}


async def test_sign_in_sets_a_host_only_secure_cookie_and_sign_out_ends_the_session(client):
    nonce_reply = await client.get("/api/v1/auth/nonce")
    assert nonce_reply.headers["cache-control"] == "no-store"
    nonce_cookie = nonce_reply.headers["set-cookie"]
    assert nonce_cookie.startswith(f"{NONCE_COOKIE}=")
    assert "HttpOnly" in nonce_cookie and "SameSite=strict" in nonce_cookie

    reply = await sign_in(client, sub="111", name="Some One")
    assert reply.status_code == 200, reply.text
    assert reply.json() == {"id": "google:111", "email": "someone@gmail.com", "role": "user"}
    cookie = next(c for c in reply.headers.get_list("set-cookie") if c.startswith(f"{SESSION_COOKIE}="))
    attributes = {a.strip().split("=")[0].lower() for a in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite", "path"} <= attributes and "domain" not in attributes
    assert "Path=/" in cookie and "SameSite=lax" in cookie and "max-age" not in attributes

    assert (await client.get("/api/v1/me")).json()["id"] == "google:111"
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    me = await client.get("/api/v1/me")
    assert me.status_code == 401 and error(me) == "NOT_SIGNED_IN"


async def test_every_api_route_needs_a_session(client):
    for path in ("/api/v1/me", "/api/v1/campaigns", ADMIN_ROUTE):
        reply = await client.get(path)
        assert reply.status_code == 401 and error(reply) == "NOT_SIGNED_IN", path


async def test_the_first_sign_in_creates_the_user_and_later_ones_refresh_the_email(client):
    await sign_in(client, "old@gmail.com", sub="222")
    await sign_in(client, "new@gmail.com", sub="222")  # same Google account, changed address
    assert (await client.get("/api/v1/me")).json() == {"id": "google:222", "email": "new@gmail.com", "role": "user"}


@pytest.mark.parametrize("change", ["missing", "different"])
async def test_a_token_without_this_browsers_nonce_is_refused(client, change):
    await client.get("/api/v1/auth/nonce")
    payload = {"sub": "1", "email": "someone@gmail.com", "email_verified": True}
    if change == "different":
        payload["nonce"] = "replayed-from-elsewhere"
    reply = await client.post("/api/v1/auth/google", json={"credential": json.dumps(payload)})
    assert reply.status_code == 401 and error(reply) == "INVALID_TOKEN"
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_invalid_tokens_unverified_emails_and_outages_are_refused(client, google):
    assert error(await client.post("/api/v1/auth/google", json={"credential": "forged"})) == "INVALID_TOKEN"
    unverified = await sign_in(client, email_verified=False)
    assert unverified.status_code == 401 and error(unverified) == "EMAIL_NOT_VERIFIED"
    google.unavailable = True
    outage = await sign_in(client)
    assert outage.status_code == 503 and error(outage) == "SIGN_IN_UNAVAILABLE"


async def test_the_allow_list_is_checked_at_sign_in_and_on_every_request(client, app):
    app.state.sign_in.policy = AccessPolicy(allowed="friend@gmail.com,@uni.edu")
    stranger = await sign_in(client, "stranger@gmail.com")
    assert stranger.status_code == 403 and error(stranger) == "SIGN_IN_NOT_ALLOWED"
    personal = await sign_in(client, "student@uni.edu")  # a uni.edu address without the Workspace hd claim
    assert personal.status_code == 403
    assert (await sign_in(client, "student@uni.edu", sub="s-1", hd="uni.edu")).status_code == 200

    app.state.sign_in.policy = AccessPolicy(allowed="friend@gmail.com")  # uni.edu removed while signed in
    assert (await client.get("/api/v1/me")).status_code == 401
    app.state.sign_in.policy = AccessPolicy(allowed="friend@gmail.com,@uni.edu")
    assert (await client.get("/api/v1/me")).status_code == 401  # that session was revoked, not just refused


async def test_admin_comes_from_configuration_on_every_request(client, app):
    await sign_in(client, "admin@gmail.com")
    assert (await client.get("/api/v1/me")).json()["role"] == "admin"
    assert (await client.get(ADMIN_ROUTE)).status_code == 200
    app.state.sign_in.policy = AccessPolicy(admins="")  # removed from ATLAS_ADMIN_EMAILS
    assert (await client.get(ADMIN_ROUTE)).status_code == 403


async def test_workspace_domains_grant_admin_but_a_lookalike_address_does_not(client):
    await sign_in(client, "ta@staff.example.edu", sub="ta-1", hd="staff.example.edu")
    assert (await client.get("/api/v1/me")).json()["role"] == "admin"
    await sign_in(client, "admin@staff.example.edu", sub="fake-1")  # no hd: a personal account using the address
    assert (await client.get("/api/v1/me")).json()["role"] == "user"


async def test_dev_headers_are_ignored(client):
    no_session = await client.get("/api/v1/me", headers={"X-Dev-User": "dev-user", "X-Dev-Role": "admin"})
    assert no_session.status_code == 401
    await sign_in(client)
    assert (await client.get(ADMIN_ROUTE, headers={"X-Dev-Role": "admin"})).status_code == 403
    me = (await client.get("/api/v1/me", headers={"X-Dev-User": "dev-user"})).json()
    assert me["email"] == "someone@gmail.com"


async def test_sessions_end_after_an_idle_hour_or_twelve_hours(client, clock):
    await sign_in(client)
    clock.advance(minutes=59)
    assert (await client.get("/api/v1/me")).status_code == 200  # activity resets the idle timer
    clock.advance(minutes=59)
    assert (await client.get("/api/v1/me")).status_code == 200
    clock.advance(minutes=61)
    assert (await client.get("/api/v1/me")).status_code == 401  # idle too long

    await sign_in(client)
    for _ in range(14):  # active every 50 minutes for 11 h 40 min: still signed in
        clock.advance(minutes=50)
        assert (await client.get("/api/v1/me")).status_code == 200
    clock.advance(minutes=50)  # 12 h 30 min after sign-in: past the absolute limit despite the activity
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_signing_in_again_ends_the_previous_session(client, app):
    await sign_in(client)
    first = client.cookies.get(SESSION_COOKIE)
    await sign_in(client)
    assert client.cookies.get(SESSION_COOKIE) != first
    async with browser(app) as other:
        other.cookies.set(SESSION_COOKIE, first)
        assert (await other.get("/api/v1/me")).status_code == 401


async def test_an_admin_can_sign_a_user_out_everywhere(client, app):
    async with browser(app) as user:
        await sign_in(user, "someone@gmail.com", sub="333")
        await sign_in(client, "admin@gmail.com")
        revoked = await client.delete("/api/v1/admin/users/google:333/sessions")
        assert revoked.status_code == 200 and revoked.json()["revoked_sessions"] == 1
        assert (await user.get("/api/v1/me")).status_code == 401
        assert (await user.delete("/api/v1/admin/users/google:333/sessions")).status_code == 401


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"},
    {"Origin": "null"},
    {"Origin": ORIGIN, "Sec-Fetch-Site": "cross-site"},
])
async def test_cross_site_writes_are_refused_sign_in_included(client, headers):
    await sign_in(client)
    for path in ("/api/v1/auth/logout", "/api/v1/auth/google", "/api/v1/campaigns"):
        reply = await client.post(path, json={}, headers=headers)
        assert reply.status_code == 403 and error(reply) == "CROSS_SITE_REQUEST", path
    assert (await client.get("/api/v1/me")).status_code == 200  # still signed in: the logout was refused


async def test_a_write_without_an_origin_is_refused(app, google, clock):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as no_origin:
        reply = await no_origin.post("/api/v1/auth/logout")
        assert reply.status_code == 403 and error(reply) == "CROSS_SITE_REQUEST"


async def test_sign_in_attempts_are_rate_limited(client):
    for _ in range(10):
        await client.post("/api/v1/auth/google", json={"credential": "forged"})
    limited = await client.post("/api/v1/auth/google", json={"credential": "forged"})
    assert limited.status_code == 429 and error(limited) == "TOO_MANY_REQUESTS"


async def test_only_listed_service_accounts_sign_in_without_a_nonce(client):
    listed = await sign_in(client, SMOKE, nonce=False)
    assert listed.status_code == 200 and listed.json()["role"] == "user"
    other = await sign_in(client, "other@atlas-513600.iam.gserviceaccount.com", nonce=False)
    assert other.status_code == 401 and error(other) == "INVALID_TOKEN"


async def test_an_email_already_used_by_another_account_is_refused(client):
    await sign_in(client, "shared@gmail.com", sub="first")
    clash = await sign_in(client, "shared@gmail.com", sub="second")
    assert clash.status_code == 409 and error(clash) == "EMAIL_IN_USE"


async def test_development_sign_in_is_off(client):
    assert (await client.post("/api/v1/auth/dev-login", json={})).status_code == 404


async def test_google_routes_are_off_in_development_mode():
    app = create_app(Settings(stub_services="agents,harness", workflow_enabled=False, _env_file=None))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as dev:
        assert (await dev.get("/api/v1/auth/config")).json() == {"mode": "dev", "google_client_id": None}
        assert (await dev.get("/api/v1/auth/nonce")).status_code == 404
        assert (await dev.post("/api/v1/auth/google", json={"credential": "x"})).status_code == 404
        assert (await dev.post("/api/v1/auth/logout")).status_code == 204
        assert (await dev.get("/api/v1/me", headers={"X-Dev-Role": "admin"})).json()["role"] == "admin"
    await app.state.store.close()
    await app.state.documents.close()
