"""Public request and response bodies (docs/design/api.md).

Like messages.py, these are lenient on purpose: request bodies accept extra fields and response models keep any
extra keys that views.py adds. To change what the frontend receives, edit views.py; add a field here when you want
it documented in the OpenAPI page.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Body(BaseModel):
    model_config = ConfigDict(extra="allow")


# --- requests ---------------------------------------------------------------------------------------------------


class CreateCampaign(Body):
    upload_id: str | None = None
    intent: str = ""
    spec: dict[str, Any] | None = None
    target_id: str | None = None
    title: str | None = None


class Answer(Body):
    content: str = ""
    spec: dict[str, Any] | None = None


class Approve(Body):
    spec_version: int


class Reason(Body):
    reason: str | None = None


class KillSwitch(Body):
    launches_enabled: bool
    reason: str | None = None


class AllowEndpoint(Body):
    url: str
    note: str = ""


class DevLogin(Body):
    email: str | None = None


class GoogleSignIn(BaseModel):
    credential: str = Field(min_length=1, max_length=4096)  # the Google ID token from Google Identity Services


# --- responses --------------------------------------------------------------------------------------------------


class CampaignSummary(Body):
    id: str
    title: str = ""
    status: str
    phase: str
    stop_reason: str | None = None
    objective: str | None = None
    endpoint: str | None = None  # "METHOD /path": runs are comparable only for the same request
    experiments: int = 0
    headline: str | None = None
    health: str
    created_at: str
    finished_at: str | None = None


class CampaignDetail(CampaignSummary):
    iteration: int = 0
    spec_version: int | None = None
    approved_spec_version: int | None = None
    pending_questions: list[str] = Field(default_factory=list)
    current_service: dict[str, Any] = Field(default_factory=dict)
    remaining_budget: dict[str, Any] = Field(default_factory=dict)
    round: dict[str, Any] | None = None
    estimate: dict[str, Any] | None = None
    last_stop_decision: dict[str, Any] | None = None
    last_event_seq: int = 0


class Page(Body):
    items: list[Any]
    next_cursor: str | None = None


class EventPage(Body):
    items: list[dict[str, Any]]
    last_seq: int
