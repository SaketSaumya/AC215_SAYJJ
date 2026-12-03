"""Owner: Yuanke. Evidence, estimate, analysis feedback and stop decisions. Starter endpoints; extend freely."""

from fastapi import APIRouter, Depends, Query

from atlas_coordinator.api.deps import load_campaign
from atlas_coordinator.workflow.estimate import compute_estimate, evidence_is_usable, reported_stop_decisions
from atlas_coordinator.workflow.models import CampaignRecord

router = APIRouter(prefix="/api/v1/campaigns/{campaign_id}", tags=["analysis"])


@router.get("/evidence")
async def evidence(quality: str | None = Query(default=None), record: CampaignRecord = Depends(load_campaign)):
    items = [e.evidence for e in sorted(record.experiments.values(), key=lambda e: e.iteration) if e.evidence]
    if quality:
        items = [e for e in items if (e.get("quality") or {}).get("status") == quality.upper()]
    return items


@router.get("/estimate")
async def estimate(record: CampaignRecord = Depends(load_campaign)) -> dict:
    return compute_estimate(record)


@router.get("/feedback")
async def feedback(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    ordered = sorted(record.experiments.values(), key=lambda e: e.iteration)
    items = []
    for e in ordered:
        if not e.analysis:
            continue
        item = {"experiment_id": e.id, "iteration": e.iteration, **e.analysis}
        if e.evidence and not evidence_is_usable(e.evidence):
            item["feedback"] = {
                **(item.get("feedback") or {}),
                "findings": [
                    f"Requested {e.evidence.get('offered_rps')} rps; measured {e.evidence.get('achieved_rps')} rps. "
                    "Incomplete evidence does not establish performance at the requested rate."
                ],
                "recommendations": [
                    "Check load-generator limits and shared host resources before retesting the requested rate."
                ],
            }
        items.append(item)
    return items


@router.get("/stop-decisions")
async def stop_decisions(record: CampaignRecord = Depends(load_campaign)) -> list[dict]:
    return reported_stop_decisions(record)
