"""Parse a description for form review without creating or launching a campaign."""
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from atlas_contracts.campaign import Target
from atlas_contracts.request import CampaignRequest, RequestUnderstandingResult
from atlas_coordinator.api.deps import User, current_user
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.clients.http import ServiceCallError

router = APIRouter(prefix="/api/v1/requests", tags=["requests"])


class PreviewRequest(BaseModel):
    description: str = Field(min_length=1, max_length=20000)
    target: Target


@router.post("/preview", response_model=RequestUnderstandingResult)
async def preview(body: PreviewRequest, request: Request, user: User = Depends(current_user)):
    if not body.description.strip():
        raise ApiError(422, "EMPTY_DESCRIPTION", "Enter a description first.")
    preview_id = str(uuid4())
    try:
        return await request.app.state.gateway.call(
            "request_understanding",
            CampaignRequest(request_id=preview_id, session_id=preview_id, user_id=user.id,
                            intent=body.description, spec={"target": body.target.model_dump(exclude_none=True)}),
            campaign_id=preview_id,
        )
    except ServiceCallError as exc:
        raise ApiError(503, "PREVIEW_UNAVAILABLE", "ATLAS could not read the description. Please try again.") from exc
