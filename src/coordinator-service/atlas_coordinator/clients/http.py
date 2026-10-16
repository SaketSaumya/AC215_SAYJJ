"""HTTP client for one internal service (agents-service or harness-service)."""

import asyncio
import logging
from typing import Any

import httpx

from atlas_coordinator.operations import Operation

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class ServiceCallError(Exception):
    """A call to agents-service or harness-service failed."""

    def __init__(
        self, operation: str, message: str, *, status: int | None = None, retryable: bool = False, detail: Any = None
    ) -> None:
        super().__init__(f"{operation}: {message}")
        self.operation = operation
        self.status = status
        self.retryable = retryable
        self.detail = detail


class HttpServiceClient:
    """Sends one operation with its timeout, retrying transient failures with exponential backoff."""

    def __init__(
        self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None, backoff_seconds: float = 0.2
    ) -> None:
        self._client = httpx.AsyncClient(base_url=base_url.rstrip("/"), transport=transport)
        self._backoff = backoff_seconds

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self, op: Operation, body: dict[str, Any] | None, *, path_params: dict[str, str], headers: dict[str, str]
    ) -> Any:
        url = op.path.format(**path_params)
        last_error: ServiceCallError | None = None
        for attempt in range(op.retries + 1):
            if attempt:
                await asyncio.sleep(self._backoff * 2 ** (attempt - 1))
            try:
                response = await self._client.request(
                    op.method,
                    url,
                    json=body if op.method != "GET" else None,
                    headers=headers,
                    timeout=op.timeout_seconds,
                )
            except httpx.TimeoutException as exc:
                last_error = ServiceCallError(
                    op.name, f"timed out after {op.timeout_seconds}s", retryable=True, detail=str(exc)
                )
                continue
            except httpx.TransportError as exc:
                last_error = ServiceCallError(op.name, f"transport error: {exc}", retryable=True)
                continue
            if response.status_code in RETRYABLE_STATUS:
                last_error = ServiceCallError(
                    op.name,
                    f"HTTP {response.status_code}",
                    status=response.status_code,
                    retryable=True,
                    detail=_body(response),
                )
                continue
            if response.status_code >= 400:
                raise ServiceCallError(
                    op.name, f"HTTP {response.status_code}", status=response.status_code, detail=_body(response)
                )
            return _body(response)
        assert last_error is not None
        log.warning("operation %s failed after %d attempts: %s", op.name, op.retries + 1, last_error)
        raise last_error


def _body(response: httpx.Response) -> Any:
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return {"raw": response.text}
