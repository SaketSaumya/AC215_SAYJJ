"""Cross-site write refusal (auth/origin.py), sign-in rate limiting and client addresses (auth/ratelimit.py), tokens
(auth/sessions.py)."""

import pytest
from starlette.datastructures import Headers

from atlas_coordinator.auth.origin import cross_site_reason, parse_origins
from atlas_coordinator.auth.ratelimit import RateLimiter, client_address
from atlas_coordinator.auth.sessions import new_token, token_hash

ALLOWED = parse_origins("https://atlas.example/, http://localhost:3000")


def reason(method="POST", path="/api/v1/campaigns", **headers):
    return cross_site_reason(method, path, Headers(headers={k.replace("_", "-"): v for k, v in headers.items()}),
                             ALLOWED)


def test_writes_from_the_ui_are_accepted():
    assert reason(origin="https://atlas.example") is None
    assert reason(origin="HTTP://LOCALHOST:3000", sec_fetch_site="same-origin") is None


@pytest.mark.parametrize("headers", [
    {},  # no Origin
    {"origin": "null"},
    {"origin": "https://evil.example"},
    {"origin": "https://atlas.example.evil.example"},  # prefix tricks fail an exact match
    {"origin": "https://atlas.example", "sec_fetch_site": "cross-site"},
    {"origin": "https://atlas.example", "sec_fetch_site": "same-site"},
])
def test_writes_from_elsewhere_are_refused(headers):
    assert reason(**headers) is not None


def test_reads_and_non_api_paths_are_not_checked():
    assert reason(method="GET", origin="https://evil.example") is None
    assert reason(method="OPTIONS") is None
    assert reason(path="/readyz") is None


def test_rate_limit_per_client_and_overall():
    now = [0.0]
    limiter = RateLimiter(per_minute=2, clock=lambda: now[0])
    assert limiter.allow("a") and limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")  # another client has its own allowance
    now[0] = 61
    assert limiter.allow("a")  # the window slid past the old attempts


def test_rate_limit_global_cap():
    limiter = RateLimiter(per_minute=1, clock=lambda: 0.0)
    assert all(limiter.allow(f"client-{i}") for i in range(10))
    assert not limiter.allow("client-10")  # ten times one client's allowance in total


def test_client_address_trusts_only_the_proxies_it_is_told_about():
    headers = Headers(headers={"x-forwarded-for": "6.6.6.6, 203.0.113.7, 10.0.0.2"})
    assert client_address("10.0.0.9", headers, 0) == "10.0.0.9"  # no proxies: the socket peer
    assert client_address("10.0.0.9", headers, 2) == "203.0.113.7"  # the entry Cloud Run added, not the spoofed one
    assert client_address("10.0.0.9", Headers(headers={}), 2) == "10.0.0.9"


def test_tokens_are_long_random_and_stored_only_as_a_hash():
    token = new_token()
    assert len(token) >= 43 and token != new_token()
    assert token_hash(token) == token_hash(token) and token not in token_hash(token) and len(token_hash(token)) == 64
