"""Draft or repair a user flow with the Flow Drafting agent, for review in the form. Creates nothing.

Input values never leave the coordinator for the agent: the body carries input names, and any value in
`current_flow` is blanked here before the request is built.
"""
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, ValidationError

from atlas_contracts.flow_draft import (
    MAX_API_DOCUMENT_CHARS,
    MAX_DESCRIPTION_CHARS,
    FlowDraftRequest,
    FlowDraftResult,
    FlowFailure,
    FlowInputName,
)
from atlas_coordinator.api.deps import User, current_user
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.clients.http import ServiceCallError

router = APIRouter(prefix="/api/v1/flows", tags=["flows"])


class DraftBody(BaseModel):
    description: str = Field(min_length=1, max_length=MAX_DESCRIPTION_CHARS)
    api_document: str = Field(min_length=1, max_length=MAX_API_DOCUMENT_CHARS)
    api_document_name: str | None = Field(default=None, max_length=200)
    inputs: list[FlowInputName] = Field(default_factory=list, max_length=20)
    current_flow: dict[str, Any] | None = None  # a UserFlow; input values are blanked before it goes on
    failure: FlowFailure | None = None


@router.post("/draft", response_model=FlowDraftResult)
async def draft(body: DraftBody, request: Request, user: User = Depends(current_user)) -> FlowDraftResult:
    if not body.description.strip():
        raise ApiError(422, "EMPTY_DESCRIPTION", "Describe the journey first.")
    if not body.api_document.strip():
        raise ApiError(422, "EMPTY_API_DOCUMENT", "Upload the service's API document first.")
    current = None
    if body.current_flow is not None:
        inputs = body.current_flow.get("inputs") if isinstance(body.current_flow.get("inputs"), list) else []
        current = {**body.current_flow,
                   "inputs": [{**i, "value": ""} if isinstance(i, dict) else i for i in inputs]}
    draft_id = str(uuid4())
    try:
        draft_request = FlowDraftRequest(
            request_id=draft_id, description=body.description, api_document=body.api_document,
            api_document_name=body.api_document_name, inputs=body.inputs, current_flow=current, failure=body.failure,
        )
    except ValidationError as exc:
        raise ApiError(422, "INVALID_FLOW_DRAFT_REQUEST", "The flow to repair is not valid.",
                       [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()[:5]]) from exc
    try:
        return await request.app.state.gateway.call("flow_drafting", draft_request, campaign_id=draft_id)
    except ServiceCallError as exc:
        raise ApiError(503, "FLOW_DRAFT_UNAVAILABLE", "ATLAS could not draft the flow. Please try again.") from exc
