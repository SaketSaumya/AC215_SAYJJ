"""Deterministic stand-ins for the model calls, used when Gemini is not configured (no GEMINI_API_KEY) or a
component is explicitly set to "rules". They plug into the agents' own interfaces, so the real component code still
runs around them:

- `RuleBasedExtractor` implements Request Understanding's `LLM.extract(prompt)`: it reads the draft and the user
  message out of the prompt and extracts only what the text states (regular expressions, no guessing). Remi's
  service.py still does the merging, required fields, questions and defaults.
- `RuleBasedPlanningBackend` implements the Planning Agent's `PlanningBackend` (generate/review/revise): bisection
  over the request rate using `PlanningContext.history`. Lareina's ExperimentPlanningAgent still runs its bounded
  critic loop and deterministic proposal checks around it.
"""

import json
import re
from typing import Any

from atlas_contracts.experiment import ExperimentSpec, LoadProfile
from atlas_contracts.planning import (
    Critique,
    Justification,
    PlanningContext,
    PlanningDecision,
    ProposeResult,
    StopResult,
)

from atlas_agents.planning.forecast import forecast_budget, measured_bounds

SAMPLE_IMAGE = "ghcr.io/grafana/quickpizza-local:latest"  # the platform's approved sample target

_URL = re.compile(r"https?://[^\s,;)]+", re.IGNORECASE)
_IMAGE = re.compile(r"\b[a-z0-9][\w.-]*(?:/[\w.-]+)+(?::[\w.-]+)?\b", re.IGNORECASE)
_PORT = re.compile(r"\bport\s*(\d{2,5})\b", re.IGNORECASE)
_LEADING_NUMBER = re.compile(r"^\s*(\d{2,5})\b")  # "8080, and ..." answering "Which port ...?"
_LATENCY = re.compile(r"\bp\s*(95|99)\b[^0-9]{0,25}?(\d+(?:\.\d+)?)\s*ms", re.IGNORECASE)
_ERRORS = re.compile(r"\berrors?(?:\s*rate)?\b[^0-9%]{0,25}?(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
_REQUEST = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD)\s+(/[^\s,;]*)")
_AT_RPS = re.compile(r"\bat\s+(\d+)\s*(?:rps|req(?:uests)?\s*/\s*s|requests per second)\b", re.IGNORECASE)
_BUDGET = re.compile(r"\$\s*(\d+(?:\.\d+)?)")
_CAPACITY = re.compile(r"capacity|max(?:imum)?\s+(?:rps|load|throughput|rate)|breaking point|how many requests", re.I)


def _between(prompt: str, start: str, end: str) -> str | None:
    """The last occurrence (the prompt template has examples before the real values)."""
    begin = prompt.rfind(start)
    if begin < 0:
        return None
    begin += len(start)
    stop = prompt.find(end, begin)
    end = stop if stop >= 0 else None
    return prompt[begin:end]


class RuleBasedExtractor:
    """Request Understanding without a model: extracts stated values only."""

    async def extract(self, prompt: str) -> dict[str, Any]:
        raw_draft = _between(prompt, "Draft: ", "\n")
        message = (_between(prompt, "<user_message>", "</user_message>") or "").strip()
        state: dict[str, Any] = json.loads(raw_draft) if raw_draft else {}
        target: dict[str, Any] = dict(state.get("target") or {})
        specs: list[dict[str, Any]] = [dict(s) for s in state.get("specs") or []] or [{}]
        spec = specs[0]

        if (url := _URL.search(message)) is not None:
            target = {"type": "endpoint", "url": url.group(0).rstrip("./")}
        elif "quickpizza" in message.lower() and not _IMAGE.search(_REQUEST.sub(" ", message)):
            target = {"type": "docker_image", "image": SAMPLE_IMAGE, "port": 3333, "health_path": "/"}
        elif (image := _IMAGE.search(_REQUEST.sub(" ", _URL.sub(" ", message)))) is not None:  # not a path or URL
            target = {**target, "type": "docker_image", "image": image.group(0)}
        if target.get("type") == "docker_image":
            port = _PORT.search(message) or (_LEADING_NUMBER.search(message) if "port" not in target else None)
            if port is not None:
                target["port"] = int(port.group(1))

        if (rate := _AT_RPS.search(message)) is not None and not _CAPACITY.search(message):
            spec["objective"] = {"type": "performance_characterization"}
            spec["workload"] = {**(spec.get("workload") or {}), "target_rps": int(rate.group(1))}
        elif _CAPACITY.search(message):
            spec["objective"] = {"type": "capacity_estimation"}
        slo = dict(spec.get("slo") or {})
        for percentile, value in _LATENCY.findall(message):
            slo[f"p{percentile}_latency_ms"] = float(value)
        if (errors := _ERRORS.search(message)) is not None:
            slo["max_error_rate"] = float(errors.group(1)) / 100
        if slo:
            spec["slo"] = slo
        if (request := _REQUEST.search(message)) is not None:
            spec["workload"] = {**(spec.get("workload") or {}), "method": request.group(1), "path": request.group(2)}

        out: dict[str, Any] = {"target": target, "specs": specs}
        if (budget := _BUDGET.search(message)) is not None:
            out["total_budget_usd"] = float(budget.group(1))
        elif state.get("total_budget_usd") is not None:
            out["total_budget_usd"] = state["total_budget_usd"]
        return out


# Why the service rejects a request, by HTTP status: (what the user should check, unverified hypothesis)
REJECTION_HINTS = {
    "400": ("the request body and parameters", "The service does not accept this body or these parameters."),
    "401": ("the authentication headers", "The endpoint needs authentication."),
    "403": ("the authentication headers and permissions", "The request is not allowed for these credentials."),
    "404": ("the path", "The path does not exist on this service."),
    "405": ("the method", "The service does not accept this method on this path."),
    "415": ("the Content-Type header", "The service does not accept this content type."),
    "422": ("the request body", "The service does not accept this body."),
}
DEFAULT_HINT = ("the method, path, headers and body", "The request does not match the service's API.")


def rejected_request(status_codes: dict[str, int]) -> tuple[str, float] | None:
    """(dominant status, share) when the service rejected the request itself: at least 90% of responses are 4xx other
    than 408 and 429 (timeouts and rate limits can be effects of load). More or less load cannot fix a rejected
    request, so searching over rates would only waste experiments."""
    total = sum(status_codes.values())
    rejected = {c: n for c, n in status_codes.items() if c.startswith("4") and c not in ("408", "429")}
    if not total or sum(rejected.values()) < 0.9 * total:
        return None
    return max(rejected, key=rejected.get), sum(rejected.values()) / total


class RuleBasedPlanningBackend:
    """Capacity search by bisection over the measured history; characterization measures the requested rate once.

    Every proposal carries a budget forecast (planning/forecast.py). Before the first experiment, a budget that cannot
    cover even the fewest experiments the objective needs stops the campaign with BUDGET_EXHAUSTED and says what is
    missing. Once evidence exists, the planner keeps going: each further experiment still narrows the answer.
    """

    def __init__(
        self, duration_seconds: int = 20, warmup_seconds: int = 5, start_rps: int = 50, precision: float = 0.10
    ) -> None:
        self.duration_seconds = duration_seconds
        self.warmup_seconds = warmup_seconds
        self.start_rps = start_rps
        self.precision = precision

    async def generate(self, context: PlanningContext) -> PlanningDecision:
        decision = self._decide(context)
        if decision.type != "PROPOSE":
            return decision
        # Price future experiments at the planner's usual length, not this one's, which may be cut to the runtime left.
        # When this proposal is the only experiment left (characterization, last bisection step), its length is exact.
        warmup = self.warmup_seconds
        max_seconds = context.campaign_spec.constraints.execution.max_experiment_duration_sec
        seconds = warmup + min(self.duration_seconds, max_seconds - warmup)
        forecast = forecast_budget(context, seconds, start_rps=self.start_rps, precision=self.precision)
        if forecast.max_experiments == 1:
            proposed = decision.proposal.load.total_duration_seconds
            forecast = forecast_budget(context, proposed, start_rps=self.start_rps, precision=self.precision)
        measured = any(measured_bounds(context.history))  # rejected or failed runs leave no bounds to build on
        if not measured and not forecast.fits:
            return _stop("BUDGET_EXHAUSTED", forecast.shortfall())
        rationale = f"{decision.justification.rationale} {forecast.summary()}."
        return decision.model_copy(update={"justification": Justification(rationale=rationale)})

    def _decide(self, context: PlanningContext) -> PlanningDecision:
        spec = context.campaign_spec
        execution = spec.constraints.execution
        history = context.history
        for item in history:
            if (rejected := rejected_request(item.status_codes)) is not None:
                code, share = rejected
                method = getattr(spec.workload.method, "value", spec.workload.method)
                rate = f" at {item.offered_rps:g} rps" if item.offered_rps is not None else ""
                return _stop(
                    "INSUFFICIENT_INFORMATION",
                    f"The service answered {share:.0%} of requests to {method} {spec.workload.path} with HTTP {code}"
                    f"{rate}: the request is wrong, not the load. Check {REJECTION_HINTS.get(code, DEFAULT_HINT)[0]}, "
                    "then start a new test.",
                )
        passes, fails = measured_bounds(history)
        if context.remaining_budget.experiments < 1:
            return _stop("BUDGET_EXHAUSTED", "No experiment slots remain.")

        warmup = self.warmup_seconds
        duration = min(
            self.duration_seconds,
            execution.max_experiment_duration_sec - warmup,
            context.remaining_budget.runtime_seconds - warmup,
        )
        if duration < 1:
            return _stop("BUDGET_EXHAUSTED", "Not enough runtime left for warm-up plus a measurement.")

        objective = getattr(spec.objective.type, "value", spec.objective.type)
        if objective == "performance_characterization":
            target_rps = spec.workload.target_rps
            if target_rps is None:
                return _stop("INSUFFICIENT_INFORMATION", "Characterization needs workload.target_rps.")
            if passes or fails:
                return _stop("OBJECTIVE_REACHED", f"Measured at the requested {target_rps} rps.")
            return self._propose(int(target_rps), duration, warmup, execution.max_concurrency, "characterization")

        rejected = {h.proposal.load.rate_rps for h in history if h.status == "REJECTED"}
        if passes and [f for f in fails if f > max(passes)]:
            low = max(passes)
            high = min(f for f in fails if f > low)
            if (high - low) / low <= self.precision or high - low <= 1:  # rates are whole numbers
                return _stop("OBJECTIVE_REACHED", f"Capacity is between {low:g} and {high:g} rps.")
            rate = round((low + high) / 2)
        elif passes:
            rate = round(max(passes) * 2)
            if rate > execution.max_rps:
                if max(passes) >= execution.max_rps:
                    return _stop("NO_FEASIBLE_EXPERIMENT", f"The SLO held up to max_rps ({execution.max_rps} rps).")
                rate = execution.max_rps
        elif fails:
            if min(fails) <= 1:
                return _stop("NO_FEASIBLE_EXPERIMENT", "The SLO fails even at 1 rps.")
            rate = max(1, round(min(fails) / 2))
        else:
            rate = min(self.start_rps, execution.max_rps)
        while rate in rejected and rate > 1:
            rate = max(1, round(rate * 0.75))  # never repeat a proposal the Policy Validator rejected
        why = f"bisection: passing {sorted(passes)}, failing {sorted(fails)}"
        return self._propose(rate, duration, warmup, execution.max_concurrency, why)

    @staticmethod
    def _propose(rate: int, duration: int, warmup: int, max_concurrency: int, why: str) -> ProposeResult:
        max_vus = max(10, min(max_concurrency, 1000))
        load = LoadProfile(
            rate_rps=rate,
            duration_seconds=duration,
            warmup_seconds=warmup,
            pre_allocated_vus=min(max_vus, max(5, rate // 4)),
            max_vus=max_vus,
        )
        return ProposeResult(
            proposal=ExperimentSpec(load=load, hypothesis=f"Latency and errors stay within the SLO at {rate} rps."),
            justification=Justification(
                rationale=f"{why}. VUs are load-generator workers sized for the rate; not an HTTP concurrency claim."
            ),
        )

    async def review(self, context: PlanningContext, decision: PlanningDecision) -> Critique:
        return Critique(verdict="PASS")  # the agent's deterministic proposal checks run before this

    async def revise(
        self, context: PlanningContext, decision: PlanningDecision, critique: Critique
    ) -> PlanningDecision:
        return await self.generate(context)


def _stop(reason: str, rationale: str) -> StopResult:
    return StopResult(reason=reason, justification=Justification(rationale=rationale))
