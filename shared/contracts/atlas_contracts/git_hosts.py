"""Git hosts ATLAS may clone from (ATLAS_ALLOWED_GIT_HOSTS on the harness). Provisioning clones a repository from
inside the platform, so a host is allowed only by exact name: checking that a name merely looks public is not
enough (127.0.0.1.nip.io resolves to loopback, "svc.cluster.local." is an internal name)."""

import os
from urllib.parse import urlsplit

DEFAULT_GIT_HOSTS = ("github.com", "gitlab.com", "bitbucket.org", "codeberg.org")


def git_hosts_from_env() -> tuple[str, ...]:
    """Comma-separated host names, such as github.com,git.example.edu; the public hosts above when unset."""
    raw = os.environ.get("ATLAS_ALLOWED_GIT_HOSTS") or ""
    hosts = [h.strip().lower() for h in raw.split(",") if h.strip()]
    return tuple(hosts) or DEFAULT_GIT_HOSTS


def git_host_allowed(url: str, hosts: tuple[str, ...] | list[str]) -> bool:
    """https on the default port, no credentials, and a host named exactly as on the list (no subdomains)."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and port in (None, 443) and parts.username is None and parts.password is None
            and (parts.hostname or "") in {h.strip().lower() for h in hosts})
