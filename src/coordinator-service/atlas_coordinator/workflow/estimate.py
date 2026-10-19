"""Deterministic capacity estimate from valid evidence (workflow.md §6).

Placeholder for the shared `estimate` computation tool (owner: Yuanke). The stop rules and the final report use it.
"""

from typing import Any

from atlas_coordinator.workflow.models import CampaignRecord

USABLE_QUALITY = ("VALID", "PARTIAL")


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
                "slo_passed": bool(slos) and all(s.get("status") == "PASS" for s in slos),
                "slo_failed": any(s.get("status") == "FAIL" for s in slos),
            }
        )
    return rows


def compute_estimate(record: CampaignRecord) -> dict[str, Any]:
    usable = [r for r in evidence_rows(record) if r["quality"] in USABLE_QUALITY and r["offered_rps"] is not None]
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
