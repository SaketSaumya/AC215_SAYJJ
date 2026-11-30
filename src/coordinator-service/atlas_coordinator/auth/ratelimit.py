"""Limiting sign-in attempts.

POST /auth/google is the only route that works without a session, and each attempt verifies a signature and may write
to the database. A one-minute sliding window per client address, plus a global cap as a backstop, keeps it cheap to
run. The limit is per coordinator process.
"""

import threading
import time
from collections import deque
from collections.abc import Callable, Mapping

WINDOW_SECONDS = 60.0
GLOBAL_FACTOR = 10  # all clients together get ten times one client's allowance


class RateLimiter:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self.global_per_minute = per_minute * GLOBAL_FACTOR
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self._clock()
        cutoff = now - WINDOW_SECONDS
        with self._lock:
            while self._all and self._all[0] <= cutoff:
                self._all.popleft()
            for client in list(self._hits):  # forget clients with no recent attempts
                hits = self._hits[client]
                while hits and hits[0] <= cutoff:
                    hits.popleft()
                if not hits:
                    del self._hits[client]
            hits = self._hits.setdefault(key, deque())
            if len(hits) >= self.per_minute or len(self._all) >= self.global_per_minute:
                return False
            hits.append(now)
            self._all.append(now)
            return True


def client_address(peer: str | None, headers: Mapping[str, str], trusted_proxy_hops: int) -> str:
    """The client's address. With N trusted proxies in front, each appending to X-Forwarded-For, the client is the Nth
    entry from the right; entries further left were written by the client and could be anything."""
    if trusted_proxy_hops > 0:
        entries = [e.strip() for e in (headers.get("x-forwarded-for") or "").split(",") if e.strip()]
        if len(entries) >= trusted_proxy_hops:
            return entries[-trusted_proxy_hops]
    return peer or "unknown"
