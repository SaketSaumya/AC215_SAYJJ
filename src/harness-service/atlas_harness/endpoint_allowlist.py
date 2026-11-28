"""The running endpoints ATLAS may send load to. The harness keeps the list and enforces it itself (Request Validator,
endpoint registration, and before every run), so it holds even if a request reaches the harness some other way.

Two sources, combined:
- configured: ATLAS_ALLOWED_ENDPOINTS, set with the deployment. Always allowed; changed only in the configuration.
- added: entries an administrator adds or removes from ATLAS (Settings → Allowed endpoints), kept in
  <runtime_dir>/allowlist/endpoints.json. Editing can be switched off (ATLAS_ENDPOINT_ALLOWLIST_EDITABLE=false),
  e.g. where sign-in does not yet verify who an administrator is.

The list is read on every use, so a change applies to the next request and the next run.
"""

import json
import os
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from atlas_contracts.endpoints import AddAllowedEndpoint, AllowlistEntry, endpoint_origin

from atlas_harness.provisioning_worker.store import atomic_write

DEFAULT_ENDPOINT = "http://quickpizza:3333"  # the local sample service


def configured_endpoints_from_env() -> tuple[str, ...]:
    """ATLAS_ALLOWED_ENDPOINTS (or the older ATLAS_SAMPLE_ENDPOINTS): comma-separated origins. Unset means the local
    sample service; set to an empty string, nothing is configured (only added entries are allowed)."""
    raw = os.environ.get("ATLAS_ALLOWED_ENDPOINTS")
    if raw is None:
        raw = os.environ.get("ATLAS_SAMPLE_ENDPOINTS")
    if raw is None:
        return (DEFAULT_ENDPOINT,)
    return tuple(u.strip() for u in raw.split(",") if u.strip())


class AllowlistError(ValueError):
    """A change the allowlist refuses; the message is shown to the administrator."""


class EndpointAllowlist:
    def __init__(self, path: Path, configured: Callable[[], tuple[str, ...]] = configured_endpoints_from_env,
                 editable: bool = True) -> None:
        self.path = Path(path)
        self.configured = configured
        self.editable = editable
        self._lock = threading.Lock()

    def _configured_origins(self) -> list[str]:
        out = []
        for url in self.configured():
            try:
                origin = endpoint_origin(url)
            except ValueError:
                continue  # a malformed configuration entry allows nothing
            if origin not in out:
                out.append(origin)
        return out

    def _added(self) -> list[AllowlistEntry]:
        if not self.path.exists():
            return []
        try:
            items = json.loads(self.path.read_text())
            return [AllowlistEntry.model_validate({**item, "source": "admin"}) for item in items]
        except (OSError, ValueError, TypeError):
            return []  # unreadable: allow nothing extra rather than guess

    def entries(self) -> list[AllowlistEntry]:
        configured = self._configured_origins()
        out = [AllowlistEntry(origin=o, source="config") for o in configured]
        out += [e for e in self._added() if e.origin not in configured]
        return out

    def origins(self) -> tuple[str, ...]:
        return tuple(e.origin for e in self.entries())

    def add(self, request: AddAllowedEndpoint) -> AllowlistEntry:
        if not self.editable:
            raise AllowlistError("the allowlist is managed in the deployment's configuration here "
                                 "(ATLAS_ALLOWED_ENDPOINTS)")
        try:
            origin = endpoint_origin(request.url)
        except ValueError as exc:
            raise AllowlistError(str(exc)) from exc
        with self._lock:
            if origin in self.origins():
                raise AllowlistError(f"{origin} is already allowed")
            entry = AllowlistEntry(origin=origin, source="admin", note=request.note.strip(),
                                   added_by=request.added_by, added_at=datetime.now(timezone.utc).isoformat())
            self._save([*self._added(), entry])
        return entry

    def remove(self, origin: str) -> None:
        if not self.editable:
            raise AllowlistError("the allowlist is managed in the deployment's configuration here "
                                 "(ATLAS_ALLOWED_ENDPOINTS)")
        try:
            origin = endpoint_origin(origin)
        except ValueError as exc:
            raise AllowlistError(str(exc)) from exc
        with self._lock:
            if origin in self._configured_origins():
                raise AllowlistError(f"{origin} is set in the deployment's configuration (ATLAS_ALLOWED_ENDPOINTS); "
                                     "remove it there")
            added = self._added()
            kept = [e for e in added if e.origin != origin]
            if len(kept) == len(added):
                raise AllowlistError(f"{origin} is not on the allowlist")
            self._save(kept)

    def _save(self, entries: list[AllowlistEntry]) -> None:
        atomic_write(self.path, json.dumps([e.model_dump(exclude={"source"}) for e in entries], indent=2))
