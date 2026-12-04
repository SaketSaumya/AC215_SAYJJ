"""Deterministic capacity estimate from valid evidence (workflow.md §6).

Placeholder for the shared `estimate` computation tool (owner: Yuanke). The stop rules and the final report use it.
"""

from typing import Any

from atlas_coordinator.workflow.models import CampaignRecord


def evidence_is_usable(evidence: dict[str, Any]) -> bool:
    """Require valid measurement quality and the processor's 90% delivery floor.

    Missing throughput is tolerated for older VALID evidence; when present it must
    agree with the quality flag. Partial samples remain visible but prove no bound.
    """
    offered, achieved = evidence.get("offered_rps"), evidence.get("achieved_rps")
    return (evidence.get("quality") or {}).get("status") == "VALID" and (
        achieved is None or (offered is not None and offered > 0 and achieved >= 0.9 * offered)
    )


def characterization_covered(record: CampaignRecord) -> bool:
    wanted = record.spec_value("workload.target_rps")
    return wanted is not None and any(
        e.evidence and evidence_is_usable(e.evidence) and e.evidence.get("offered_rps") == wanted
        for e in record.experiments.values()
    )


def reported_stop_reason(record: CampaignRecord) -> str | None:
    """Correct historical false successes on read without rewriting the audit trail."""
    reason = record.stop_reason.value if record.stop_reason else None
    if (reason == "OBJECTIVE_REACHED"
            and record.spec_value("objective.type") == "performance_characterization"
            and not characterization_covered(record)):
        return "INSUFFICIENT_INFORMATION"
    return reason


def evidence_rows(record: CampaignRecord) -> list[dict[str, Any]]:
    """One summary per experiment with evidence, in iteration order."""
    rows = []
    for experiment in sorted(record.experiments.values(), key=lambda e: e.iteration):
        evidence = experiment.evidence or {}
        if not evidence:
            continue
        slos = evidence.get("slo_results") or []
        rows.append(
            {
                "experiment_id": experiment.id,
                "iteration": experiment.iteration,
                "offered_rps": evidence.get("offered_rps"),
                "quality": (evidence.get("quality") or {}).get("status"),
                "achieved_rps": evidence.get("achieved_rps"),
                "usable": evidence_is_usable(evidence),
                "slo_passed": bool(slos) and all(s.get("status") == "PASS" for s in slos),
                "slo_failed": any(s.get("status") == "FAIL" for s in slos),
            }
        )
    return rows


def compute_estimate(record: CampaignRecord) -> dict[str, Any]:
    usable = [r for r in evidence_rows(record) if r["usable"] and r["offered_rps"] is not None]
    passing = [r["offered_rps"] for r in usable if r["slo_passed"]]
    failing = [r["offered_rps"] for r in usable if r["slo_failed"]]
    lower = max(passing) if passing else None
    upper_candidates = [rate for rate in failing if lower is None or rate > lower]
    upper = min(upper_candidates) if upper_candidates else None
    width = (upper - lower) / lower if lower and upper else None
    return {
        "capacity": {
            "lower_rps": lower,
            "upper_rps": upper,
            "point_rps": (lower + upper) / 2 if lower and upper else None,
            "relative_width": width,
            "valid_experiments": len(usable),
            "experiment_ids": [r["experiment_id"] for r in usable],
        }
    }


def reported_stop_decisions(record: CampaignRecord) -> list[dict[str, Any]]:
    decisions = list(record.stop_decisions)
    reason = reported_stop_reason(record)
    if decisions and record.stop_reason and reason != record.stop_reason.value:
        decisions[-1] = {**decisions[-1], "reason": reason, "estimate": compute_estimate(record),
                         "explanation": "Conclusion corrected: incomplete evidence does not establish performance "
                                        "at the requested load. Original execution events are retained."}
    return decisions
