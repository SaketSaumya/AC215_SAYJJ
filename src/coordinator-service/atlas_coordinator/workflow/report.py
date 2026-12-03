"""Final report (workflow step 14): evidence, estimate, uncertainty, limits. Built deterministically."""

from typing import Any

from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.estimate import (
    compute_estimate,
    evidence_rows,
    reported_stop_reason,
    evidence_is_usable,
)
from atlas_coordinator.workflow.models import CampaignRecord


def build_report(record: CampaignRecord) -> dict[str, Any]:
    estimate = compute_estimate(record)
    capacity = estimate["capacity"]
    findings, hypotheses, uncertainties = [], [], []
    for experiment in sorted(record.experiments.values(), key=lambda e: e.iteration):
        feedback = experiment.feedback or {}
        if experiment.evidence and not evidence_is_usable(experiment.evidence):
            e = experiment.evidence
            findings.append(
                f"Requested {e.get('offered_rps')} rps; measured {e.get('achieved_rps')} rps. "
                "Incomplete evidence does not establish performance at the requested rate."
            )
        else:
            findings += feedback.get("findings", [])
        hypotheses += feedback.get("hypotheses", [])
        uncertainties += (experiment.analysis or {}).get("uncertainties", [])
    rows = evidence_rows(record)
    invalid = [r for r in rows if not r["usable"]]
    if capacity["relative_width"] is not None:
        uncertainties.insert(0, f"capacity interval width {capacity['relative_width']:.0%}")
    if invalid:
        uncertainties.append(
            f"{len(invalid)} experiment(s) had incomplete or invalid measurements; requested load is not established"
        )
    limits = []
    if record.stop_reason and record.stop_reason.value == "BUDGET_EXHAUSTED":
        limits.append("the campaign budget ended the investigation")
    max_rps = record.spec_value("constraints.execution.max_rps")
    if max_rps and capacity["upper_rps"] is None and capacity["lower_rps"]:
        limits.append(f"no SLO failure observed up to {capacity['lower_rps']:g} rps (max_rps {max_rps})")
    return {
        "campaign_id": record.id,
        "status": record.status.value,
        "stop_reason": reported_stop_reason(record),
        "objective": record.spec_value("objective"),
        "estimate": estimate,
        "uncertainty": list(dict.fromkeys(uncertainties)),
        "limits": limits,
        "findings": list(dict.fromkeys(findings)),
        "hypotheses": list(dict.fromkeys(hypotheses)),  # never confirmed
        "experiments": rows,
        "remaining_budget": record.remaining_budget,
        "defaults_applied": sorted(
            p
            for p, src in (record.approved_spec.field_sources if record.approved_spec else {}).items()
            if src == "default"
        ),
        "notes": record.spec_value("notes", ""),
        "flow": _flow_result(record),
        "generated_at": utcnow().isoformat(),
    }


def _flow_result(record: CampaignRecord) -> dict[str, Any] | None:
    """The latest user-flow evidence (objective flow_verification), or None."""
    flows = [
        e.evidence["flow"]
        for e in sorted(record.experiments.values(), key=lambda e: e.iteration)
        if (e.evidence or {}).get("flow")
    ]
    return flows[-1] if flows else None
