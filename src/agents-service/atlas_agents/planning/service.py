"""Bounded planning workflow, independent of the model SDK."""

import asyncio
import logging
from typing import Protocol

from pydantic import ValidationError

from atlas_contracts.planning import (
    Critique,
    PlanningContext,
    PlanningDecision,
    PlanningFailedResult,
    PlanningResult,
)

logger = logging.getLogger(__name__)


class PlanningBackend(Protocol):
    """Implemented by a fake backend in tests and Gemini in agent.py."""

    async def generate(
        self, context: PlanningContext
    ) -> PlanningDecision: ...

    async def review(
        self,
        context: PlanningContext,
        decision: PlanningDecision,
    ) -> Critique: ...

    async def revise(
        self,
        context: PlanningContext,
        decision: PlanningDecision,
        critique: Critique,
    ) -> PlanningDecision: ...


class ExperimentPlanningAgent:
    def __init__(
        self,
        backend: PlanningBackend,
        max_revisions: int = 2,
        timeout_seconds: float = 90,
    ):
        if not 0 <= max_revisions <= 2:
            raise ValueError("max_revisions must be between 0 and 2")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

        self.backend = backend
        self.max_revisions = max_revisions
        self.timeout_seconds = timeout_seconds

    async def plan(self, context: PlanningContext) -> PlanningResult:
        try:
            return await asyncio.wait_for(
                self._plan(context),
                timeout=self.timeout_seconds,
            )
        except TimeoutError:
            return PlanningFailedResult(
                reason="TIMEOUT",
                message="Planning exceeded its time limit.",
            )
        except ValidationError:
            return PlanningFailedResult(
                reason="INVALID_MODEL_OUTPUT",
                message="Model output did not match the planning contract.",
            )
        except Exception as exc:
            # SDK exception text can contain credentials or request data. Log
            # only the category and numeric HTTP status, not the raw exception.
            code = getattr(exc, "code", None)
            logger.error(
                "Planning failed: exception=%s, http_status=%s",
                type(exc).__name__,
                code if type(code) is int else "unavailable",
            )
            return PlanningFailedResult(
                reason="MODEL_ERROR",
                message="Planning could not complete.",
            )

    async def _plan(self, context: PlanningContext) -> PlanningResult:
        campaign_id = context.campaign_id

        logger.info(
            "campaign=%s planner started",
            campaign_id,
        )

        decision = await self.backend.generate(context)

        logger.info(
            "campaign=%s planner output=%s",
            campaign_id,
            decision.model_dump_json(),
        )

        for revision in range(self.max_revisions + 1):
            logger.info(
                "campaign=%s review started revision=%d/%d",
                campaign_id,
                revision,
                self.max_revisions,
            )

            issues = self._check_proposal(context, decision)

            if issues:
                critique = Critique(
                    verdict="REVISE",
                    issues=issues,
                    suggestions=[
                        "Revise the decision to satisfy these limits."
                    ],
                )
                review_source = "deterministic_checks"
            else:
                critique = await self.backend.review(context, decision)
                review_source = "critic"

            logger.info(
                "campaign=%s review source=%s verdict=%s issues=%s suggestions=%s",
                campaign_id,
                review_source,
                critique.verdict,
                critique.issues,
                critique.suggestions,
            )

            if critique.verdict == "PASS":
                logger.info(
                    "campaign=%s planning completed result=%s revisions=%d",
                    campaign_id,
                    decision.type,
                    revision,
                )
                return decision

            if critique.verdict == "REJECT":
                logger.info(
                    "campaign=%s planning failed reason=REVIEW_REJECTED",
                    campaign_id,
                )
                return PlanningFailedResult(
                    reason="REVIEW_REJECTED",
                    message="The critic rejected the planning decision.",
                    critique=critique,
                )

            if revision == self.max_revisions:
                logger.info(
                    "campaign=%s planning failed reason=REVISION_LIMIT_REACHED",
                    campaign_id,
                )
                return PlanningFailedResult(
                    reason="REVISION_LIMIT_REACHED",
                    message="The decision still needs revision.",
                    critique=critique,
                )

            logger.info(
                "campaign=%s reviser started revision=%d",
                campaign_id,
                revision + 1,
            )

            decision = await self.backend.revise(
                context, decision, critique
            )

            logger.info(
                "campaign=%s reviser output=%s",
                campaign_id,
                decision.model_dump_json(),
            )

        raise RuntimeError("Unreachable planning state")

    @staticmethod
    def _check_proposal(
        context: PlanningContext,
        decision: PlanningDecision,
    ) -> list[str]:
        if decision.type != "PROPOSE":
            return []

        campaign = context.campaign_spec
        limits = campaign.constraints.execution
        budget = context.remaining_budget
        load = decision.proposal.load
        issues = []

        if budget.experiments < 1:
            issues.append("No experiment slots remain.")

        if budget.cost_usd <= 0:
            issues.append("No cost budget remains.")

        if load.rate_rps > limits.max_rps:
            issues.append("The proposed RPS exceeds the campaign limit.")

        if load.total_duration_seconds > limits.max_experiment_duration_sec:
            issues.append("Warm-up plus measurement exceeds the experiment time limit.")

        if load.total_duration_seconds > budget.runtime_seconds:
            issues.append("The experiment exceeds the remaining runtime budget.")

        if (
            campaign.objective.type.value == "performance_characterization"
            and load.rate_rps != campaign.workload.target_rps
        ):
            issues.append("Preserve the user's characterization target_rps.")

        return issues
