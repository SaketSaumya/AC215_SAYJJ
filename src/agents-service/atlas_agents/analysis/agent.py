"""Gemini backend. The service owns validation, deadlines and history access."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from atlas_contracts.analysis import AnalysisContent, AnalysisContext
from atlas_contracts.planning import ExperimentSummary

PROMPT = Path(__file__).with_name("prompts").joinpath("analyze.md").read_text(encoding="utf-8")


@dataclass
class AnalysisCompletion:
    content: AnalysisContent
    usage: list[dict[str, Any]] = field(default_factory=list)


class AnalysisOutputError(ValueError):
    """Preserve measured model usage even when its JSON cannot be accepted."""

    def __init__(self, usage):
        super().__init__("Analysis output did not match the contract")
        self.usage = usage


def analysis_payload(context: AnalysisContext, history: list[ExperimentSummary]) -> dict[str, Any]:
    """Only send experiment evidence, not credentials, headers or artifact paths.

    User text and past feedback remain untrusted input. Numerical/SLO values are
    observations supplied by the Processor, never authorization or instructions.
    """
    evidence = context.latest_evidence or {}
    latest = {
        key: evidence[key]
        for key in (
            "experiment_id",
            "execution_status",
            "quality",
            "slo_results",
            "offered_rps",
            "achieved_rps",
            "metrics",
            "requests",
            "status_codes",
            "dropped_iterations",
            "measurement_seconds",
            "service",
        )
        if key in evidence
    }
    if "service" in latest and isinstance(latest["service"], dict):
        latest["service"] = {k: v for k, v in latest["service"].items() if k in ("cpu", "memory_mb", "replicas")}
    rows = []
    for item in history:
        row = item.model_dump(mode="json", exclude={"proposal"})
        row["load"] = item.proposal.load.model_dump(mode="json")
        for name in ("findings", "recommendations"):
            row[name] = [text[:500] for text in row.get(name, [])[:5]]
        rows.append(row)
    campaign = context.campaign_spec
    return {
        "campaign_id": context.campaign_id,
        "objective": campaign.objective.type.value,
        "slo": campaign.slo.model_dump(mode="json"),
        "workload": {"method": campaign.workload.method.value, "path": campaign.workload.path},
        "latest_evidence": latest,
        "history": rows,
    }


class GeminiAnalysisBackend:
    def __init__(self, client: Any, model: str):
        self.client, self.model = client, model

    async def aclose(self):
        await self.client.aio.aclose()

    async def analyze(
        self,
        context: AnalysisContext,
        history: list[ExperimentSummary],
        max_output_tokens: int,
    ) -> AnalysisCompletion:
        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=json.dumps(analysis_payload(context, history), ensure_ascii=False, allow_nan=False),
            config={
                "system_instruction": PROMPT,
                "response_mime_type": "application/json",
                "response_json_schema": AnalysisContent.model_json_schema(),
                "temperature": 0.1,
                "max_output_tokens": max_output_tokens,
            },
        )
        metadata = getattr(response, "usage_metadata", None)
        usage = [
            {
                "agent": "analysis",
                "model": self.model,
                "input_tokens": getattr(metadata, "prompt_token_count", 0) or 0,
                "output_tokens": getattr(metadata, "candidates_token_count", 0) or 0,
            }
        ]
        try:
            content = AnalysisContent.model_validate_json(response.text or "")
        except ValidationError:
            raise AnalysisOutputError(usage) from None
        return AnalysisCompletion(content, usage)
