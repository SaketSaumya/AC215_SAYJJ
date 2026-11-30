"""Verifying Google ID tokens.

`google-auth` checks the signature against Google's published keys, the issuer, the audience (the platform's OAuth
client ID) and the expiry. ATLAS checks the rest (`email_verified`, the nonce, who may sign in) in service.py.

Google rotates its signing keys and says how long each copy may be cached (`Cache-Control: max-age`). `CachingRequest`
honours that, so the keys are fetched about once per rotation period instead of on every sign-in.
"""

import asyncio
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from google.auth import exceptions, transport
from google.oauth2 import id_token

CLOCK_SKEW_SECONDS = 10


class InvalidToken(Exception):
    """The token is forged, expired, for another client, or otherwise unusable."""


class SignInUnavailable(Exception):
    """Google's signing keys could not be fetched."""


@dataclass(frozen=True)
class GoogleClaims:
    subject: str  # `sub`: the account's permanent ID
    email: str
    email_verified: bool
    hosted_domain: str | None  # `hd`: the Google Workspace domain, absent for other accounts
    name: str | None
    nonce: str | None

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "GoogleClaims":
        subject, email = payload.get("sub"), payload.get("email")
        if not isinstance(subject, str) or not subject or not isinstance(email, str) or not email:
            raise InvalidToken("the token has no subject or email")
        verified = payload.get("email_verified")
        return cls(
            subject=subject,
            email=email,
            email_verified=verified is True or verified == "true",  # documented as a boolean, sometimes a string
            hosted_domain=payload.get("hd") or None,
            name=payload.get("name") or None,
            nonce=payload.get("nonce") or None,
        )


class TokenVerifier(Protocol):
    async def verify(self, credential: str) -> GoogleClaims: ...


class _Response(transport.Response):
    def __init__(self, status: int, headers: Mapping[str, str], data: bytes) -> None:
        self._status, self._headers, self._data = status, dict(headers), data

    @property
    def status(self) -> int:
        return self._status

    @property
    def headers(self) -> Mapping[str, str]:
        return self._headers

    @property
    def data(self) -> bytes:
        return self._data


_MAX_AGE = re.compile(r"max-age=(\d+)")


class CachingRequest(transport.Request):
    """The HTTP transport google-auth uses, over httpx, caching successful GETs for their `max-age`."""

    def __init__(self, client: httpx.Client | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._client = client or httpx.Client(timeout=10)
        self._clock = clock
        self._cache: dict[str, tuple[float, _Response]] = {}
        self._lock = threading.Lock()

    def __call__(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs) -> _Response:
        if method == "GET":
            with self._lock:
                cached = self._cache.get(url)
            if cached and cached[0] > self._clock():
                return cached[1]
        try:
            reply = self._client.request(method, url, content=body, headers=headers, timeout=timeout or 10)
        except httpx.HTTPError as exc:
            raise exceptions.TransportError(f"could not reach {url}: {exc}") from exc
        response = _Response(reply.status_code, reply.headers, reply.content)
        if method == "GET" and reply.status_code == 200:
            found = _MAX_AGE.search(reply.headers.get("cache-control", ""))
            if found and int(found.group(1)) > 0:
                with self._lock:
                    self._cache[url] = (self._clock() + int(found.group(1)), response)
        return response


class GoogleVerifier:
    def __init__(self, client_id: str, request: transport.Request | None = None,
                 verify: Callable[..., Mapping[str, Any]] = id_token.verify_oauth2_token) -> None:
        if not client_id:
            raise ValueError("a Google OAuth client ID is required")  # without it the audience would go unchecked
        self.client_id = client_id
        self._request = request or CachingRequest()
        self._verify = verify

    async def verify(self, credential: str) -> GoogleClaims:
        try:
            payload = await asyncio.to_thread(
                self._verify, credential, self._request, self.client_id, clock_skew_in_seconds=CLOCK_SKEW_SECONDS
            )
        except exceptions.TransportError as exc:
            raise SignInUnavailable(str(exc)) from exc
        except (ValueError, exceptions.GoogleAuthError) as exc:
            raise InvalidToken(str(exc)) from exc
        return GoogleClaims.from_payload(payload)
