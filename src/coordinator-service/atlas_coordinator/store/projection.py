"""CampaignRecord → evidence-store documents (atlas_persistence.documents describes the collections).

The campaign record in PostgreSQL is the coordinator's working state; these documents are the durable, per-experiment
evidence that the Planning Agent's history (and later the agents' read-only tools and the UI) read. Every document
has a deterministic _id, so re-running the projection after each step is an idempotent upsert.
"""

from typing import Any

from atlas_persistence.documents import DEPLOYMENTS, EXPERIMENTS, PLANNING_RESULTS, REPORTS

from atlas_coordinator.workflow.models import CampaignRecord


def campaign_documents(record: CampaignRecord) -> dict[str, list[dict[str, Any]]]:
    common = {"campaign_id": record.id, "owner_id": record.owner_id, "session_id": record.session_id}
    experiments = [
        {
            "_id": experiment.id,
            **common,
            "iteration": experiment.iteration,
            "status": experiment.status,
            "spec": experiment.spec,
            "justification": experiment.justification,
            "policy_decisions": experiment.policy_decisions,
            "run_ids": experiment.run_ids,
            "runs": experiment.runs,
            "evidence": experiment.evidence,
            "feedback": experiment.feedback,
            "analysis": experiment.analysis,
        }
        for experiment in record.experiments.values()
    ]
    planning = [
        {"_id": f"{record.id}:{n}", **common, "index": n, **result} for n, result in enumerate(record.planning_results)
    ]
    rounds = record.rounds + ([record.round] if record.round else [])
    deployments = [
        {
            "_id": f"{rnd.deployment_id}:{rnd.attempt}",
            **common,
            "iteration": rnd.iteration,
            "attempt": rnd.attempt,
            "deployment_id": rnd.deployment_id,
            "status": rnd.provisioning,
            "service": rnd.service,
            "service_endpoint": rnd.service_endpoint,
            "host_endpoint": rnd.host_endpoint,
            "proposal": rnd.provisioning_proposal,
            "authorized": rnd.authorized_provisioning,
            "worker": rnd.deployment,
            "cleaned": rnd.deployment_cleaned,
        }
        for rnd in rounds
        if rnd.provisioning_proposal or rnd.deployment
    ]
    reports = (
        [{"_id": record.id, **common, "status": record.status.value, "report": record.report}] if record.report else []
    )
    return {EXPERIMENTS: experiments, PLANNING_RESULTS: planning, DEPLOYMENTS: deployments, REPORTS: reports}
