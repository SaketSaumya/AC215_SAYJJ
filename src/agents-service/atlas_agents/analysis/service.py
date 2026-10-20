"""Bounded analysis orchestration, independent of the model SDK and HTTP layer."""

import asyncio
import logging
import math
from typing import Protocol

from pydantic import ValidationError

from atlas_contracts.analysis import AnalysisContext, AnalysisResult, ExperimentFeedback
from atlas_contracts.planning import ExperimentSummary

from .agent import AnalysisCompletion, AnalysisOutputError
from .basic import analyze as analyze_rules

log = logging.getLogger(__name__)


class AnalysisBackend(Protocol):
    async def analyze(
        self,
        context: AnalysisContext,
        history: list[ExperimentSummary],
        max_output_tokens: int,
    ) -> AnalysisCompletion: ...


class EvidenceHistory(Protocol):
    async def history(self, campaign_id: str, limit: int = 20) -> list[ExperimentSummary]: ...


class ResultAnalysisAgent:
    def __init__(
        self,
        backend: AnalysisBackend | None = None,
        *,
        history: EvidenceHistory | None = None,
        timeout_seconds: float = 90,
        history_limit: int = 20,
        max_output_tokens: int = 2048,
    ):
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("analysis timeout must be finite and positive")
        if not 1 <= history_limit <= 50 or max_output_tokens < 1:
            raise ValueError("invalid analysis history/token limit")
        self.backend, self.history = backend, history
        self.timeout_seconds, self.history_limit, self.max_output_tokens = (
            timeout_seconds,
            history_limit,
            max_output_tokens,
        )

    @property
    def mode(self):
        return "gemini" if self.backend is not None else "rules"

    async def aclose(self):
        close = getattr(self.backend, "aclose", None)
        if close is not None:
            await close()

    def _failure(self, reason: str, usage=None) -> AnalysisResult:
        # A failed model call is explicit, not a successful rule-based answer.
        return AnalysisResult(
            status="FAILED",
            mode=self.mode,
            reason=reason,
            feedback=ExperimentFeedback(),
            uncertainties=[f"Analysis unavailable: {reason}."],
            usage=usage or [],
        )

    async def analyze(self, context: AnalysisContext, token_allowance: int | None = None) -> AnalysisResult:
        if token_allowance is not None and token_allowance <= 0:
            return self._failure("TOKEN_BUDGET_EXHAUSTED")
        tokens = min(self.max_output_tokens, token_allowance) if token_allowance is not None else self.max_output_tokens
        try:
            # The deadline covers the history query, model call, and SDK retries.
            return await asyncio.wait_for(self._analyze(context, tokens), timeout=self.timeout_seconds)
        except TimeoutError:
            return self._failure("TIMEOUT")
        except AnalysisOutputError as exc:
            return self._failure("INVALID_MODEL_OUTPUT", exc.usage)
        except (ValidationError, ValueError):
            return self._failure("INVALID_MODEL_OUTPUT")
        except Exception as exc:
            # SDK messages can contain user data or credentials; log the type only.
            log.warning("Analysis invocation failed (%s)", type(exc).__name__)
            return self._failure("MODEL_ERROR")

    async def _analyze(self, context: AnalysisContext, tokens: int) -> AnalysisResult:
        evidence = context.latest_evidence or {}
        if (evidence.get("quality") or {}).get("status") not in ("VALID", "PARTIAL"):
            return AnalysisResult(
                status="SKIPPED",
                mode=self.mode,
                reason="NO_USABLE_EVIDENCE",
                feedback=ExperimentFeedback(),
                uncertainties=["No usable latest evidence; no performance or SLO conclusion was generated."],
            )
        history = []
        if self.history is not None:
            try:
                history = await self.history.history(context.campaign_id, self.history_limit)
            except TimeoutError:
                raise
            except Exception as exc:
                log.warning("Analysis history unavailable (%s)", type(exc).__name__)
                return self._failure("HISTORY_UNAVAILABLE")
        # The Coordinator may already have projected the latest experiment into
        # MongoDB. Do not present that row as a separate previous experiment.
        latest_id = evidence.get("experiment_id")
        history = [item for item in history if item.experiment_id != latest_id]
        if self.backend is None:
            result = AnalysisResult.model_validate({**analyze_rules(context.model_dump(mode="json")), "mode": "rules"})
        else:
            completion = await self.backend.analyze(context, history, tokens)
            result = AnalysisResult(**completion.content.model_dump(), mode="gemini", usage=completion.usage)

        known = {item.experiment_id for item in history}
        if latest_id:
            known.add(latest_id)
        if set(result.referenced_experiment_ids) - known:
            return self._failure("UNKNOWN_REFERENCES", result.usage)
        # Require provenance for generated findings; unknown or absent citations
        # must not enter the planner as if they were supported observations.
        if self.backend is not None:
            if not result.feedback.findings:
                return self._failure("INVALID_MODEL_OUTPUT", result.usage)
            if not result.referenced_experiment_ids or (
                latest_id and latest_id not in result.referenced_experiment_ids
            ):
                return self._failure("UNKNOWN_REFERENCES", result.usage)
        uncertainties = list(result.uncertainties)
        if self.history is None:
            uncertainties.append("Historical evidence was not retrieved; analysis uses the latest evidence only.")
        elif not history:
            uncertainties.append("No previous experiment history is available for this campaign.")
        if self.backend is None and history:
            uncertainties.append(
                "Rule-based analysis interprets the latest evidence; historical comparison requires Gemini mode."
            )
        if (evidence.get("quality") or {}).get("status") == "PARTIAL":
            uncertainties.append("Latest evidence is PARTIAL and cannot establish performance at the offered load.")
        return result.model_copy(update={"uncertainties": list(dict.fromkeys(uncertainties))[:20]})
