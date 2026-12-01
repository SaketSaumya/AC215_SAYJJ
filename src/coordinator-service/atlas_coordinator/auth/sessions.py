"""Session and nonce tokens, and the cookies that carry them.

- A session token is 256 random bits. The browser keeps it in an HttpOnly cookie; the database keeps only its SHA-256,
  so a read of the table does not reveal a usable session.
- The `__Host-` prefix makes browsers refuse the cookie unless it is Secure, has no Domain and has Path=/, so no
  subdomain or plain-HTTP page can set or overwrite it. Cookies are always Secure: the coordinator receives plain HTTP
  from its proxy, so it cannot tell from the request. Browsers accept Secure cookies on http://localhost.
- The nonce is a one-time value for the next sign-in. Google copies it into the ID token; the server compares it with
  this cookie, so a captured token cannot be replayed from somewhere else.
"""

import hashlib
import secrets

from fastapi import Response

SESSION_COOKIE = "__Host-atlas_session"
NONCE_COOKIE = "__Host-atlas_nonce"
NONCE_SECONDS = 300


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_nonce() -> str:
    return secrets.token_urlsafe(16)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def set_session_cookie(response: Response, token: str) -> None:
    # No Max-Age: the browser drops it when closed, and the server enforces the 12-hour and idle limits regardless.
    response.set_cookie(SESSION_COOKIE, token, path="/", secure=True, httponly=True, samesite="lax")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


def set_nonce_cookie(response: Response, nonce: str) -> None:
    response.set_cookie(NONCE_COOKIE, nonce, max_age=NONCE_SECONDS, path="/", secure=True, httponly=True,
                        samesite="strict")


def clear_nonce_cookie(response: Response) -> None:
    response.delete_cookie(NONCE_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
