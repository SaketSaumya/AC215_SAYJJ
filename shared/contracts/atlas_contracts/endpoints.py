"""Running-endpoint targets. ATLAS loads only endpoints an administrator has allowlisted (ATLAS_ALLOWED_ENDPOINTS on
the harness): nobody can point the load generator at a service they do not run. An endpoint is an origin
(scheme, host and port); the workload's path is added to it."""

from urllib.parse import urlsplit


def endpoint_origin(url: str) -> str:
    """`HTTP://Host:8080/` -> `http://host:8080`. Raises ValueError for anything but an http(s) origin."""
    parts = urlsplit(url.strip())
    if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise ValueError("an endpoint must be an http(s) origin such as http://host:8080, without a path")
    try:
        parts.port  # noqa: B018 - raises for an invalid port
    except ValueError as exc:
        raise ValueError("the endpoint's port is not valid") from exc
    return f"{parts.scheme}://{parts.netloc}".lower()


def allowed_origins(urls: list[str] | tuple[str, ...]) -> set[str]:
    """The allowlist as origins; entries that are not origins are ignored."""
    out = set()
    for url in urls:
        try:
            out.add(endpoint_origin(url))
        except ValueError:
            continue
    return out
