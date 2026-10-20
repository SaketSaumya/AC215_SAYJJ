"""Planning history from the evidence store.

`summarize_experiment` turns one `experiments` document into the Planning Agent's `ExperimentSummary`
(atlas_contracts.planning). `HistoryReader` reads a campaign's history from MongoDB; it only reads, so agents-service
can use it as its `query_experiment_evidence` tool with the read-only `atlas_agent_ro` user.
"""

from typing import Any

from pydantic import ValidationError
from pymongo.asynchronous.database import AsyncDatabase

from atlas_contracts.experiment import ExperimentSpec
from atlas_contracts.planning import ExperimentSummary, SloOutcome

from atlas_persistence.documents import EXPERIMENTS

DEFAULT_LIMIT = 20  # compact context: the planner sees at most the 20 most recent experiments
_STATUSES = {"PROPOSED", "AUTHORIZED", "RUNNING", "FINISHED", "FAILED", "REJECTED", "CANCELLED"}


def _metric(evidence: dict[str, Any], slo: str, metric_type: str) -> float | None:
    for result in evidence.get("slo_results") or []:
        if result.get("slo") == slo and result.get("observed") is not None:
            return float(result["observed"])
    for metric in evidence.get("metrics") or []:
        if (metric.get("type") or "").lower() == metric_type and metric.get("value") is not None:
            return float(metric["value"])
    return None


def summarize_experiment(doc: dict[str, Any]) -> ExperimentSummary | None:
    """None when the stored proposal does not match the ExperimentSpec contract (it is then left out)."""
    try:
        proposal = ExperimentSpec.model_validate(doc.get("spec") or {})
    except ValidationError:
        return None

    decisions = doc.get("policy_decisions") or []
    last = decisions[-1] if decisions else {}
    status = str(doc.get("status") or "PROPOSED").upper()
    rejection = None
    if (last.get("status") or "").upper() == "REJECTED" and not doc.get("runs"):
        status = "REJECTED"
        violations = ", ".join(last.get("violations") or [])
        rejection = last.get("reason") or violations or "rejected by policy"
    if status not in _STATUSES:
        status = "FAILED"

    evidence = doc.get("evidence") or {}
    slo_results = [
        SloOutcome(slo=r["slo"], limit=float(r["limit"]), observed=float(r["observed"]), status=r["status"])
        for r in evidence.get("slo_results") or []
        if r.get("status") in ("PASS", "FAIL") and r.get("limit") is not None and r.get("observed") is not None
    ]
    quality = ((evidence.get("quality") or {}).get("status") or "").upper() or None
    # The compact history keeps numerical PASS/FAIL observations only, but its
    # overall verdict must still account for NOT_EVALUATED SLOs. Otherwise one
    # known PASS plus one missing metric incorrectly tells the planner all passed.
    outcomes = [r.get("status") for r in evidence.get("slo_results") or []]
    slo_passed = None
    if quality in ("VALID", "PARTIAL"):
        if "FAIL" in outcomes:
            slo_passed = False
        elif outcomes and all(outcome == "PASS" for outcome in outcomes):
            slo_passed = True
    feedback = doc.get("feedback") or {}
    return ExperimentSummary(
        experiment_id=str(doc["_id"]),
        iteration=max(1, int(doc.get("iteration") or 1)),
        status=status,
        proposal=proposal,
        rejection=rejection,
        quality=quality if quality in ("VALID", "PARTIAL", "INVALID") else None,
        offered_rps=evidence.get("offered_rps"),
        achieved_rps=evidence.get("achieved_rps"),
        p95_latency_ms=_metric(evidence, "p95_latency_ms", "p95"),
        error_rate=_metric(evidence, "max_error_rate", "error_rate"),
        slo_results=slo_results,
        slo_passed=slo_passed,
        status_codes={str(code): int(n) for code, n in (evidence.get("status_codes") or {}).items()},
        findings=list(feedback.get("findings") or []),
        recommendations=list(feedback.get("recommendations") or []),
    )


def summarize_all(docs: list[dict[str, Any]], limit: int = DEFAULT_LIMIT) -> list[ExperimentSummary]:
    ordered = sorted(docs, key=lambda d: (d.get("iteration") or 0, str(d.get("created_at") or "")))
    summaries = [s for s in (summarize_experiment(d) for d in ordered) if s is not None]
    return summaries[-limit:]


class HistoryReader:
    """Read-only access to a campaign's experiment history."""

    def __init__(self, db: AsyncDatabase) -> None:
        self.db = db

    async def history(self, campaign_id: str, limit: int = DEFAULT_LIMIT) -> list[ExperimentSummary]:
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("history limit must be an integer from 1 to 50")
        # Bound work in MongoDB, not just after loading the entire campaign.
        # Only SELECT-like operations are used by agents-service's read-only user.
        cursor = self.db[EXPERIMENTS].find({"campaign_id": campaign_id})
        docs = (
            await cursor.sort([("iteration", -1), ("created_at", -1), ("_id", -1)])
            .limit(limit)
            .max_time_ms(2000)
            .to_list(length=limit)
        )
        return summarize_all(docs, limit)
