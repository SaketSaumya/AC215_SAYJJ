"""User intent recorded by the public API: create, answer, approve, decline, stop.

These only change the record and wake the workflow (next_run_at = now); the workflow runtime does the work.
Each command returns the events to append.
"""

from typing import Any

from atlas_coordinator.util import dig, utcnow
from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase, Status


class CommandError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _event(type_: str, message: str, **data: Any) -> dict[str, Any]:
    return {"type": type_, "level": "info", "message": message, "data": data}


def create_campaign(
    owner_id: str, intent: str, spec: dict[str, Any] | None, title: str | None = None, target_id: str | None = None
) -> tuple[CampaignRecord, list[dict[str, Any]]]:
    if not intent.strip() and not spec:
        raise CommandError(422, "VALIDATION_ERROR", "provide an intent, a spec, or both")
    record = CampaignRecord(owner_id=owner_id, intent=intent, pending_spec=spec, title=title or "", target_id=target_id)
    record.add_message("user", intent or "(structured spec only)", spec=spec, structured_only=not intent.strip())
    return record, [_event("campaign.created", "campaign created")]


def answer(record: CampaignRecord, content: str, spec: dict[str, Any] | None) -> list[dict[str, Any]]:
    if record.phase != Phase.NEEDS_INPUT:
        raise CommandError(409, "INVALID_STATE", f"campaign is {record.phase.value}, not waiting for input")
    if not content.strip() and not spec:
        raise CommandError(422, "VALIDATION_ERROR", "provide an answer, a spec, or both")
    record.add_message("user", content or "(structured answer)", spec=spec, structured_only=not content.strip())
    record.pending_spec = spec
    record.pending_questions = []
    record.phase = Phase.UNDERSTANDING
    record.next_run_at = utcnow()
    return [_event("request.answered", "user answered", round=record.understanding_round + 1)]


def _budget(spec: dict[str, Any]) -> dict[str, Any]:
    budget = dig(spec, "constraints.budget", {}) or {}
    remaining = {
        "experiments": budget.get("max_experiments"),
        "runtime_seconds": budget.get("max_total_runtime_sec"),
        "cost_usd": budget.get("max_cost_usd"),
    }
    return {k: v for k, v in remaining.items() if v is not None}


def _start(record: CampaignRecord, service: dict[str, Any]) -> None:
    record.current_service = dict(service)
    record.remaining_budget = _budget(record.spec)
    record.phase = Phase.PREPARING  # start parallel work
    record.next_run_at = utcnow()


def approve(record: CampaignRecord, user_id: str, spec_version: int, service: dict[str, Any]) -> list[dict[str, Any]]:
    """Approve the whole request. This record runs spec 0; spawn_siblings() creates the others."""
    if record.phase != Phase.AWAITING_APPROVAL:
        raise CommandError(409, "INVALID_STATE", f"campaign is {record.phase.value}, not awaiting approval")
    latest = record.latest_spec
    if latest is None or latest.version != spec_version:
        raise CommandError(409, "STALE_SPEC_VERSION", f"latest spec version is {latest.version if latest else None}")
    latest.approved_at, latest.approved_by = utcnow(), user_id
    record.approved_spec_version = latest.version
    record.campaign_index = 0
    _start(record, service)
    count = len(latest.specs)
    return [
        _event(
            "approval.granted",
            f"spec v{spec_version} approved ({count} campaign(s))",
            spec_version=spec_version,
            campaigns=count,
        )
    ]


def spawn_siblings(primary: CampaignRecord, service: dict[str, Any]) -> list[CampaignRecord]:
    """One new campaign per additional spec of the approved request, linked to the primary campaign."""
    approved = primary.approved_spec
    if approved is None or len(approved.specs) < 2:
        return []
    siblings = []
    for index in range(1, len(approved.specs)):
        sibling = CampaignRecord(
            owner_id=primary.owner_id,
            upload=primary.upload,
            upload_id=primary.upload_id,
            session_id=primary.session_id,
            campaign_index=index,
            title=f"{primary.title} [{index + 1}/{len(approved.specs)}]",
            intent=primary.intent,
            messages=[m.model_copy() for m in primary.messages],
            spec_versions=[approved.model_copy(deep=True)],
            approved_spec_version=approved.version,
            related_campaign_ids=[primary.id],
        )
        _start(sibling, service)
        siblings.append(sibling)
    return siblings


def link_siblings(record: CampaignRecord, sibling_ids: list[str]) -> list[dict[str, Any]]:
    record.related_campaign_ids = list(dict.fromkeys(record.related_campaign_ids + sibling_ids))
    if record.approved_spec and len(record.approved_spec.specs) > 1 and "[1/" not in record.title:
        record.title = f"{record.title} [1/{len(record.approved_spec.specs)}]"
    return [_event("campaigns.created", f"{len(sibling_ids)} more campaign(s) from this request", ids=sibling_ids)]


def decline(record: CampaignRecord, reason: str | None) -> list[dict[str, Any]]:
    if record.phase != Phase.AWAITING_APPROVAL:
        raise CommandError(409, "INVALID_STATE", f"campaign is {record.phase.value}, not awaiting approval")
    request_stop(record, reason or "declined by the user")
    return [_event("approval.declined", reason or "declined by the user")]


def request_stop(record: CampaignRecord, reason: str | None) -> list[dict[str, Any]]:
    if record.status != Status.ACTIVE:
        raise CommandError(409, "INVALID_STATE", f"campaign is already {record.status.value}")
    if record.stop_requested_at is None:  # repeating a stop is harmless
        record.stop_requested_at = utcnow()
        record.stop_request_reason = reason or "stopped by the user"
    record.next_run_at = utcnow()
    return [_event("stop.requested", record.stop_request_reason)]
