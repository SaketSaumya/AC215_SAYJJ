"""Stub Request Understanding agent for integration: always RESOLVED with one fixed campaign.

Same interface as RequestUnderstandingAgent, no LLM and no API key. The spec passes
the Request Validator: 10 experiments x 300 s x $0.001/s = $3, within the $5 budget.
"""

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.request import (
    CampaignRequest,
    FieldSource,
    RequestUnderstandingResult,
    UnderstandingStatus,
)

STUB_SPEC = CampaignSpec.model_validate({
    "target": {"type": "endpoint", "url": "http://quickpizza:3333"},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p99_latency_ms": 200, "max_error_rate": 0.01},
    "workload": {"method": "GET", "path": "/"},
    "constraints": {
        "budget": {"max_experiments": 10, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
        "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 300},
    },
})

_USER_FIELDS = ["target.type", "target.url", "specs[0].objective.type", "specs[0].slo.p99_latency_ms",
                "specs[0].workload.method", "specs[0].workload.path"]
_DEFAULT_FIELDS = ["total_budget_usd", "specs[0].slo.max_error_rate",
                   "specs[0].constraints.budget.max_experiments",
                   "specs[0].constraints.budget.max_total_runtime_sec",
                   "specs[0].constraints.budget.max_cost_usd",
                   "specs[0].constraints.execution.max_rps",
                   "specs[0].constraints.execution.max_concurrency",
                   "specs[0].constraints.execution.max_experiment_duration_sec"]


class StubRequestUnderstandingAgent:
    async def understand(self, request: CampaignRequest) -> RequestUnderstandingResult:
        return RequestUnderstandingResult(
            request_id=request.request_id,
            status=UnderstandingStatus.RESOLVED,
            specs=[STUB_SPEC],
            total_budget_usd=5,
            field_sources={**{p: FieldSource.USER for p in _USER_FIELDS},
                           **{p: FieldSource.DEFAULT for p in _DEFAULT_FIELDS}},
        )
