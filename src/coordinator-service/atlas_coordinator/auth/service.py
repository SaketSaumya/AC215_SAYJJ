"""Sign-in, session lookup and sign-out in google mode. The API routes (api/routers/auth.py) and `current_user`
(api/deps.py) call this; it never sees a raw token outside a request, and only token hashes are stored or logged.

Session lifetime: 12 hours from sign-in, and 1 hour without activity (ATLAS_SESSION_HOURS, ATLAS_SESSION_IDLE_MINUTES).
These follow NIST SP 800-63B's AAL2 limits. ATLAS cannot see whether the Google sign-in used a second factor, but
administrators decide where load tests may be sent and campaigns spend cloud credit, so the stricter limits apply.
Signing in again is usually one click, because Google's own session outlives ours.
"""

import hmac
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from atlas_coordinator.api.deps import User
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.auth.google import InvalidToken, SignInUnavailable, TokenVerifier
from atlas_coordinator.auth.policy import AccessPolicy, Identity
from atlas_coordinator.auth.ratelimit import RateLimiter
from atlas_coordinator.auth.sessions import new_token, token_hash
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import EmailInUse, Store
from atlas_coordinator.util import utcnow

log = logging.getLogger("atlas_coordinator.auth")

TOUCH_EVERY = timedelta(minutes=1)  # write last_seen_at at most this often
KEEP_OLD_SESSIONS = timedelta(days=7)  # expired or revoked sessions are deleted after this


def _not_signed_in() -> ApiError:
    return ApiError(401, "NOT_SIGNED_IN", "sign in to continue")


class SignInService:
    def __init__(self, settings: Settings, store: Store, verifier: TokenVerifier,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.store = store
        self.verifier = verifier
        self.policy = AccessPolicy.from_settings(settings)
        self.limiter = RateLimiter(settings.sign_in_per_minute)
        self.session_length = timedelta(hours=settings.session_hours)
        self.idle = timedelta(minutes=settings.session_idle_minutes)
        self.clock = clock

    async def sign_in(self, credential: str, nonce: str | None, previous_token: str | None,
                      client: str) -> tuple[User, str]:
        """Check a Google ID token and start a session. Returns the user and the new session token."""
        if not self.limiter.allow(client):
            log.warning("sign-in refused: TOO_MANY_REQUESTS client=%s", client)
            raise ApiError(429, "TOO_MANY_REQUESTS", "too many sign-in attempts; wait a minute and try again")
        try:
            claims = await self.verifier.verify(credential)
        except SignInUnavailable as exc:
            log.error("sign-in unavailable: Google's signing keys could not be fetched: %s", exc)
            raise ApiError(503, "SIGN_IN_UNAVAILABLE", "sign-in is unavailable; try again shortly") from exc
        except InvalidToken as exc:
            log.warning("sign-in refused: INVALID_TOKEN client=%s reason=%s", client, exc)
            raise ApiError(401, "INVALID_TOKEN", "the sign-in could not be verified") from exc

        identity = Identity(claims.email, claims.hosted_domain)
        if not self.policy.is_service_account(identity):  # service-account tokens cannot carry a nonce
            if not (nonce and claims.nonce and hmac.compare_digest(claims.nonce, nonce)):
                log.warning("sign-in refused: INVALID_TOKEN client=%s reason=nonce missing or different", client)
                raise ApiError(401, "INVALID_TOKEN", "the sign-in could not be verified; reload the page and retry")
        if not claims.email_verified:
            log.warning("sign-in refused: EMAIL_NOT_VERIFIED client=%s", client)
            raise ApiError(401, "EMAIL_NOT_VERIFIED", "this Google account's email address is not verified")
        if not self.policy.may_sign_in(identity):
            log.warning("sign-in refused: SIGN_IN_NOT_ALLOWED client=%s", client)
            raise ApiError(403, "SIGN_IN_NOT_ALLOWED", "this account is not allowed to sign in to ATLAS")

        role = self.policy.role(identity)
        try:
            user_id = await self.store.upsert_google_user(claims.subject, claims.email, claims.name,
                                                          claims.hosted_domain, role)
        except EmailInUse as exc:
            log.error("sign-in refused: EMAIL_IN_USE for google:%s", claims.subject)
            raise ApiError(409, "EMAIL_IN_USE", "another ATLAS account already uses this email address") from exc

        now = self.clock()
        if previous_token:  # the browser held a session already: end it, so one sign-in means one live session
            await self.store.revoke_session(token_hash(previous_token), now)
        token = new_token()
        await self.store.create_session(uuid.uuid4().hex, user_id, token_hash(token), now, now + self.session_length)
        await self.store.delete_old_sessions(now - KEEP_OLD_SESSIONS)
        log.info("signed in: user=%s role=%s client=%s", user_id, role, client)
        return User(id=user_id, email=claims.email, role=role), token

    async def current(self, token: str | None) -> User:
        """The signed-in user for a session token, checked against the allow and admin lists on every call."""
        if not token:
            raise _not_signed_in()
        now = self.clock()
        hashed = token_hash(token)
        session = await self.store.session_user(hashed, now, self.idle)
        if session is None:
            log.info("request with an expired, revoked or unknown session")
            raise _not_signed_in()
        identity = Identity(session.email, session.hosted_domain)
        if not self.policy.may_sign_in(identity):
            await self.store.revoke_session(hashed, now)
            log.warning("session ended: user=%s is no longer allowed to sign in", session.user_id)
            raise _not_signed_in()
        if now - session.last_seen_at >= TOUCH_EVERY:
            await self.store.touch_session(hashed, now)
        return User(id=session.user_id, email=session.email, role=self.policy.role(identity))

    async def sign_out(self, token: str | None) -> None:
        if token:
            await self.store.revoke_session(token_hash(token), self.clock())
            log.info("signed out")

    async def revoke_user(self, user_id: str, by: str) -> int:
        revoked = await self.store.revoke_user_sessions(user_id, self.clock())
        log.warning("sessions revoked: user=%s count=%d by=%s", user_id, revoked, by)
        return revoked
