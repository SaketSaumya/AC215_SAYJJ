"""Inputs and outputs of the Request Understanding Agent and Request Validator.

Follows the team LLD (Request Understanding & Validation).
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

from .campaign import CampaignSpec


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


MAX_CLARIFICATION_ROUNDS = 3


class FieldSource(str, Enum):
    USER = "user"
    INFERRED = "inferred"  # derived from what the user stated
    DEFAULT = "default"    # documented platform default


# ---------- Request Understanding ----------

class RequestDraft(_Model):
    """Draft between clarification rounds, keyed by campaign_id.
    The Coordinator loads and saves it; the agent only reads it from the
    request and returns the updated one. The LLM never touches the database."""
    campaign_id: str
    draft_spec: dict[str, Any] = {}
    field_sources: dict[str, FieldSource] = {}
    missing_fields: list[str] = []
    questions: list[str] = []                     # questions asked in the latest round
    round: int = 0


class CampaignRequest(_Model):
    """Coordinator -> Request Understanding Agent."""
    request_id: str
    user_id: str                       # set by the platform after login, never by the LLM
    campaign_id: str                   # same across clarification rounds; key of the draft
    intent: str | None = None          # natural-language goal or answer to a question
    spec: dict[str, Any] | None = None # partial CampaignSpec as JSON; wins on conflict
    draft: RequestDraft | None = None  # loaded by the Coordinator; None in the first round

    @model_validator(mode="after")
    def _intent_or_spec(self) -> "CampaignRequest":
        if not (self.intent and self.intent.strip()) and not self.spec:
            raise ValueError("either intent or spec is required")
        return self


class UnderstandingStatus(str, Enum):
    RESOLVED = "RESOLVED"
    INCOMPLETE = "INCOMPLETE"
    UNSUPPORTED = "UNSUPPORTED"


class RequestUnderstandingResult(_Model):
    """Request Understanding Agent -> Coordinator."""
    request_id: str
    status: UnderstandingStatus
    spec: CampaignSpec | None = None              # RESOLVED
    field_sources: dict[str, FieldSource] = {}    # dotted path -> source, e.g. "slo.p99_latency_ms"
    missing_fields: list[str] = []                # INCOMPLETE
    clarification_questions: list[str] = []       # INCOMPLETE
    reason: str | None = None                     # UNSUPPORTED
    draft: RequestDraft | None = None             # INCOMPLETE; the Coordinator saves it

    @model_validator(mode="after")
    def _matches_status(self) -> "RequestUnderstandingResult":
        if self.status is UnderstandingStatus.RESOLVED and self.spec is None:
            raise ValueError("RESOLVED requires spec")
        if self.status is UnderstandingStatus.INCOMPLETE and not self.clarification_questions:
            raise ValueError("INCOMPLETE requires clarification_questions")
        if self.status is UnderstandingStatus.INCOMPLETE and self.draft is None:
            raise ValueError("INCOMPLETE requires draft")
        if self.status is UnderstandingStatus.UNSUPPORTED and not self.reason:
            raise ValueError("UNSUPPORTED requires reason")
        return self


# ---------- Request Validator ----------

class ValidationStatus(str, Enum):
    ACCEPTED = "ACCEPTED"
    BLOCKED = "BLOCKED"
    REJECTED = "REJECTED"


class IssueCode(str, Enum):
    SCHEMA_INVALID = "SCHEMA_INVALID"
    MISSING_FIELD = "MISSING_FIELD"
    TARGET_UNSUPPORTED = "TARGET_UNSUPPORTED"
    SLO_REQUIRED = "SLO_REQUIRED"
    CONFLICTING_CONSTRAINTS = "CONFLICTING_CONSTRAINTS"
    LIMIT_EXCEEDS_PLATFORM = "LIMIT_EXCEEDS_PLATFORM"
    BUDGET_INFEASIBLE = "BUDGET_INFEASIBLE"
    NOT_AUTHORIZED = "NOT_AUTHORIZED"
    UNREACHABLE = "UNREACHABLE"
    IMAGE_NOT_FOUND = "IMAGE_NOT_FOUND"


REJECTING_CODES = {IssueCode.TARGET_UNSUPPORTED, IssueCode.NOT_AUTHORIZED}


class ValidationIssue(_Model):
    field: str | None = None
    code: IssueCode
    message: str


class CampaignValidationResult(_Model):
    """Request Validator -> Coordinator."""
    request_id: str
    status: ValidationStatus
    spec: CampaignSpec | None = None   # the validated spec, when ACCEPTED
    issues: list[ValidationIssue] = []

    @staticmethod
    def status_for(issues: list[ValidationIssue]) -> ValidationStatus:
        """Any REJECTED issue -> REJECTED; else any issue -> BLOCKED; else ACCEPTED."""
        if any(i.code in REJECTING_CODES for i in issues):
            return ValidationStatus.REJECTED
        if issues:
            return ValidationStatus.BLOCKED
        return ValidationStatus.ACCEPTED