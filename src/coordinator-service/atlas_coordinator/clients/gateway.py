"""One entry point for every internal call: `await gateway.call("planning", request, campaign_id=...)`.

The gateway looks the operation up in operations.py, adds the standard headers, sends it over HTTP or to the
built-in stub (per service, from ATLAS_STUB_SERVICES), and parses the reply into its draft message.
"""

import logging
from typing import Any

from pydantic import BaseModel, TypeAdapter, ValidationError

from atlas_coordinator.clients.http import HttpServiceClient, ServiceCallError
from atlas_coordinator.clients.stubs import StubServices
from atlas_coordinator.config import Settings
from atlas_coordinator.operations import Operation, get_operation

log = logging.getLogger(__name__)


class ContractError(ServiceCallError):
    """A reply did not match its message: a draft with strict_contracts on, or an agreed union contract."""


_ADAPTERS: dict[int, TypeAdapter] = {}


def _adapter(tp: Any) -> TypeAdapter:
    """TypeAdapter for reply types that are not a single model class (e.g. the PlanningResult union)."""
    if id(tp) not in _ADAPTERS:
        _ADAPTERS[id(tp)] = TypeAdapter(tp)
    return _ADAPTERS[id(tp)]


class ServiceGateway:
    def __init__(
        self,
        settings: Settings,
        *,
        http_clients: dict[str, HttpServiceClient] | None = None,
        stubs: StubServices | None = None,
    ) -> None:
        self.settings = settings
        self.stubs = stubs or StubServices()
        self._http = http_clients or {
            "agents": HttpServiceClient(settings.agents_url),
            "harness": HttpServiceClient(settings.harness_url),
        }

    async def aclose(self) -> None:
        for client in self._http.values():
            await client.aclose()

    async def call(
        self,
        name: str,
        payload: BaseModel | dict[str, Any] | None = None,
        *,
        campaign_id: str,
        path_params: dict[str, str] | None = None,
        token_allowance: int | None = None,
    ) -> Any:
        op = get_operation(name)
        params = {k: str(v) for k, v in (path_params or {}).items()}
        body = self._body(op, payload)
        headers = {"X-Campaign-Id": campaign_id}
        key = op.idempotency_key(body or {}, params) if op.idempotency_key else None
        if key:
            headers["Idempotency-Key"] = key
        if op.service == "agents":
            headers["X-Token-Allowance"] = str(token_allowance or self.settings.default_token_allowance)

        if op.service in self.settings.stubbed:
            raw = await self.stubs.handle(op.name, body or {}, params)
        else:
            raw = await self._http[op.service].request(op, body, path_params=params, headers=headers)
        log.debug("operation=%s campaign=%s key=%s", op.name, campaign_id, key)
        return self._parse(op, raw)

    @staticmethod
    def _body(op: Operation, payload: BaseModel | dict[str, Any] | None) -> dict[str, Any] | None:
        if payload is None:
            return None
        if isinstance(payload, BaseModel):
            return payload.model_dump(mode="json")
        if op.request is not None:  # validate dicts against the draft request so mistakes surface early
            return op.request.model_validate(payload).model_dump(mode="json")
        return dict(payload)

    def _parse(self, op: Operation, raw: Any) -> Any:
        if op.reply is None:
            return raw
        data = raw if isinstance(raw, dict) else {"value": raw}
        if not (isinstance(op.reply, type) and issubclass(op.reply, BaseModel)):
            try:  # a union (PROPOSE | STOP | FAILED) cannot be passed through half-parsed: it must match
                return _adapter(op.reply).validate_python(data)
            except ValidationError as exc:
                raise ContractError(op.name, "reply does not match the contract", detail=exc.errors()) from exc
        try:
            return op.reply.model_validate(data)
        except ValidationError as exc:
            if self.settings.strict_contracts or op.name == "analysis":
                raise ContractError(op.name, "reply does not match draft message", detail=exc.errors()) from exc
            log.warning("operation %s: reply does not match draft message; passing it through: %s", op.name, exc)
            return op.reply.model_construct(**data)
