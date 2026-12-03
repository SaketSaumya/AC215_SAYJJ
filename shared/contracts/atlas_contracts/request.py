"""Inputs and outputs of the Request Understanding Agent and Request Validator.

Follows the team LLD (Request Understanding & Validation).
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .campaign import CampaignSpec, Upload


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


MAX_CLARIFICATION_ROUNDS = 3

# Cost of one second of experiment time, shared by the agent's budget defaults and the
# validator's budget check. TODO: move into PlatformPolicy once it is agreed; rate to be confirmed.
COST_PER_SECOND_USD = 0.001


class FieldSource(str, Enum):
    USER = "user"
    INFERRED = "inferred"  # derived from what the user stated
    DEFAULT = "default"    # documented platform default


# ---------- Request Understanding ----------

class RequestDraft(_Model):
    """Draft between clarification rounds, keyed by session_id.
    The Coordinator loads and saves it; the agent only reads it from the
    request and returns the updated one. The LLM never touches the database."""
    session_id: str
    target: dict[str, Any] = {}                   # shared by every campaign
    specs: list[dict[str, Any]] = []              # partial spec per campaign, without target
    total_budget_usd: float | None = None
    field_sources: dict[str, FieldSource] = {}
    missing_fields: list[str] = []
    questions: list[str] = []                     # questions asked in the latest round
    round: int = 0
    # Trusted form values, applied to every campaign; never populated by model output.
    shared_settings: dict[str, Any] = {}
    form_values: dict[str, Any] = {}  # normalized flat values, including target and request budget
    conflicts: dict[str, Any] = {}   # field -> form and description alternatives


class CampaignRequest(_Model):
    """Coordinator -> Request Understanding Agent."""
    request_id: str
    user_id: str                       # set by the platform after login, never by the LLM
    # One conversation, the same across clarification rounds; key of the draft. Not a campaign id:
    # one request can become several campaigns, and the Coordinator gives each its own campaign_id.
    session_id: str
    intent: str | None = None          # natural-language goal or answer to a question
    # legacy specs: per-campaign patches; new form: shared_settings + total_budget_usd
    spec: dict[str, Any] | None = None
    # shared_settings are broadcast only after description conflicts are clarified.
    # conflict_resolution may be "form" or "description" for explicit API answers.
    draft: RequestDraft | None = None  # loaded by the Coordinator; None in the first round
    # Set only by the Coordinator after it stores the user's uploaded file. target.upload is never
    # taken from spec (user input) or from the model, so no one can point at an arbitrary path.
    upload: Upload | None = None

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
    specs: list[CampaignSpec] = []                # RESOLVED; one per campaign, same target
    total_budget_usd: float | None = Field(default=None, ge=0)  # RESOLVED; shared by all specs
    field_sources: dict[str, FieldSource] = {}    # e.g. "target.port", "specs[1].slo.p99_latency_ms"
    missing_fields: list[str] = []                # INCOMPLETE
    clarification_questions: list[str] = []       # INCOMPLETE
    reason: str | None = None                     # UNSUPPORTED
    draft: RequestDraft | None = None             # INCOMPLETE; the Coordinator saves it

    @model_validator(mode="after")
    def _matches_status(self) -> "RequestUnderstandingResult":
        if self.status is UnderstandingStatus.RESOLVED and not self.specs:
            raise ValueError("RESOLVED requires at least one spec")
        if self.status is UnderstandingStatus.RESOLVED and self.total_budget_usd is None:
            raise ValueError("RESOLVED requires total_budget_usd")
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
    BLOCKED = "BLOCKED"     # fixable by the user
    REJECTED = "REJECTED"   # cannot proceed


class IssueCode(str, Enum):
    SCHEMA_INVALID = "SCHEMA_INVALID"
    MISSING_FIELD = "MISSING_FIELD"
    TARGET_UNSUPPORTED = "TARGET_UNSUPPORTED"
    TARGET_MISMATCH = "TARGET_MISMATCH"
    SLO_REQUIRED = "SLO_REQUIRED"
    CONFLICTING_CONSTRAINTS = "CONFLICTING_CONSTRAINTS"
    LIMIT_EXCEEDS_PLATFORM = "LIMIT_EXCEEDS_PLATFORM"
    BUDGET_INFEASIBLE = "BUDGET_INFEASIBLE"
    NOT_AUTHORIZED = "NOT_AUTHORIZED"
    UNREACHABLE = "UNREACHABLE"
    UPLOAD_INVALID = "UPLOAD_INVALID"  # uploaded tar / zip missing, too large or malformed
    IMAGE_NOT_FOUND = "IMAGE_NOT_FOUND"  # not raised yet; reserved for a future image registry lookup


REJECTING_CODES = {IssueCode.TARGET_UNSUPPORTED, IssueCode.NOT_AUTHORIZED}


class ValidationIssue(_Model):
    field: str | None = None
    code: IssueCode
    message: str


class CampaignValidationResult(_Model):
    """Request Validator -> Coordinator."""
    request_id: str
    status: ValidationStatus
    specs: list[CampaignSpec] = []     # the validated specs, when ACCEPTED
    issues: list[ValidationIssue] = []

    @staticmethod
    def status_for(issues: list[ValidationIssue]) -> ValidationStatus:
        """Any REJECTED issue -> REJECTED; else any issue -> BLOCKED; else ACCEPTED."""
        if any(i.code in REJECTING_CODES for i in issues):
            return ValidationStatus.REJECTED
        if issues:
            return ValidationStatus.BLOCKED
        return ValidationStatus.ACCEPTED
