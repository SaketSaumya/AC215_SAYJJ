"""Refusing cross-site writes.

The session cookie is SameSite=Lax, so browsers already leave it off most cross-site requests. As a second check,
every POST, PUT, PATCH and DELETE under /api/ (sign-in included, which blocks signing a victim into an attacker's
account) must come from one of the origins the UI is served from:

- `Origin` must equal one of ATLAS_PUBLIC_ORIGINS exactly; a missing or `null` Origin is refused.
- `Sec-Fetch-Site`, when the browser sends it, must be `same-origin`.

Non-browser clients (the smoke test) send the public Origin themselves; cross-site request forgery is a browser
attack, so that is not a weakness.
"""

from collections.abc import Mapping

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def parse_origins(raw: str) -> frozenset[str]:
    return frozenset(o.strip().rstrip("/").lower() for o in raw.split(",") if o.strip())


def cross_site_reason(method: str, path: str, headers: Mapping[str, str], allowed: frozenset[str]) -> str | None:
    """Why the request is refused, or None when it may proceed. `headers` must be case-insensitive."""
    if method.upper() not in UNSAFE_METHODS or not path.startswith("/api/"):
        return None
    origin = (headers.get("origin") or "").strip().lower()
    if not origin or origin == "null":
        return "the request has no Origin"
    if origin not in allowed:
        return f"requests from {origin} are not accepted"
    site = headers.get("sec-fetch-site")
    if site is not None and site.strip().lower() != "same-origin":
        return f"the browser marked the request as {site.strip().lower()}"
    return None
