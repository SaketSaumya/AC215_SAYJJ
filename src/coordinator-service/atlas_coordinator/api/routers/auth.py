"""Owner: Saumya. Sign-in.

- google mode (ATLAS_AUTH_MODE=google): the browser fetches a nonce, signs in with Google, and posts the ID token to
  /auth/google, which starts a session in an HttpOnly cookie (atlas_coordinator.auth).
- dev mode: /auth/dev-login records the development user; the X-Dev-* headers pick the user (api/deps.py).
"""

from fastapi import APIRouter, Depends, Header, Request, Response

from atlas_coordinator.api.deps import User, current_user, get_settings, get_store
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.api.schemas import DevLogin, GoogleSignIn
from atlas_coordinator.auth.ratelimit import client_address
from atlas_coordinator.auth.sessions import (
    NONCE_COOKIE,
    SESSION_COOKIE,
    clear_nonce_cookie,
    clear_session_cookie,
    new_nonce,
    set_nonce_cookie,
    set_session_cookie,
)
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import Store

router = APIRouter(prefix="/api/v1", tags=["auth"])


def _google_only(settings: Settings) -> None:
    if settings.auth_mode != "google":
        raise ApiError(404, "NOT_FOUND", "Google sign-in is not enabled here")


@router.get("/auth/config")
async def auth_config(settings: Settings = Depends(get_settings)) -> dict:
    """Which sign-in the UI should show. The client ID is public."""
    return {"mode": settings.auth_mode, "google_client_id": settings.google_client_id or None}


@router.get("/auth/nonce")
async def auth_nonce(response: Response, settings: Settings = Depends(get_settings)) -> dict:
    """A one-time value for the next sign-in, also kept in a short-lived HttpOnly cookie."""
    _google_only(settings)
    nonce = new_nonce()
    set_nonce_cookie(response, nonce)
    response.headers["Cache-Control"] = "no-store"
    return {"nonce": nonce}


@router.post("/auth/google")
async def google_sign_in(body: GoogleSignIn, request: Request, response: Response,
                         settings: Settings = Depends(get_settings)) -> User:
    _google_only(settings)
    client = client_address(request.client.host if request.client else None, request.headers,
                            settings.trusted_proxy_hops)
    user, token = await request.app.state.sign_in.sign_in(
        body.credential, request.cookies.get(NONCE_COOKIE), request.cookies.get(SESSION_COOKIE), client
    )
    # Used up. A failed attempt leaves the cookie to expire on its own (5 minutes); the UI fetches a new nonce for
    # every attempt.
    clear_nonce_cookie(response)
    set_session_cookie(response, token)
    return user


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, settings: Settings = Depends(get_settings)) -> Response:
    response = Response(status_code=204)
    if settings.auth_mode == "google":
        await request.app.state.sign_in.sign_out(request.cookies.get(SESSION_COOKIE))
        clear_session_cookie(response)
    return response


@router.post("/auth/dev-login")
async def dev_login(_: DevLogin, request: Request, store: Store = Depends(get_store),
                    settings: Settings = Depends(get_settings),
                    x_dev_user: str | None = Header(default=None),
                    x_dev_role: str | None = Header(default=None)) -> User:
    if settings.auth_mode != "dev":  # checked before resolving a user, so google mode answers 404, not 401
        raise ApiError(404, "NOT_FOUND", "development sign-in is off here")
    user = await current_user(request, settings, x_dev_user, x_dev_role)
    await store.upsert_user(user.id, user.email, user.role)  # users table (PostgreSQL)
    return user


@router.get("/me")
async def me(user: User = Depends(current_user)) -> User:
    return user
