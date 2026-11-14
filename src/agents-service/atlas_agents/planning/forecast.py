"""Budget analysis and forecast for a campaign's remaining experiments.

The rule-based planner searches deterministically: it starts at `start_rps`, doubles the rate while the SLO passes
(capped at `max_rps`), and then bisects between the highest passing rate and the lowest failing rate above it until
the gap is within `precision`. Which rates come next therefore depends only on the bounds measured so far and on
whether each future experiment passes, so the forecast walks both outcomes of every future experiment and reports
the fewest and the most experiments the search can still take. A characterization objective needs one measurement.

Cost follows the Coordinator's charge: warm-up plus measurement seconds at COST_PER_SECOND_USD per experiment.
The forecast assumes every experiment yields VALID evidence; retries and PARTIAL results only add experiments.
"""

from dataclasses import dataclass

from atlas_contracts.planning import ExperimentSummary, PlanningContext, RemainingBudget
from atlas_contracts.request import COST_PER_SECOND_USD

_EPSILON = 1e-9  # float slack for comparing dollar amounts


def measured_bounds(history: list[ExperimentSummary]) -> tuple[list[float], list[float]]:
    """Offered rates whose SLO passed and failed, from VALID evidence with a known SLO outcome."""
    passes, fails = [], []
    for item in history:
        if item.quality == "VALID" and item.offered_rps is not None and item.slo_passed is not None:
            (passes if item.slo_passed else fails).append(float(item.offered_rps))
    return passes, fails


def _next_rate(low: float | None, high: float | None, max_rps: int, start_rps: int, precision: float) -> int | None:
    """The rate RuleBasedPlanningBackend proposes for these bounds, or None when the search stops."""
    if low is not None and high is not None:
        if low <= 0 or (high - low) / low <= precision or high - low <= 1:
            return None
        return round((low + high) / 2)
    if low is not None:
        return None if low >= max_rps else min(round(low * 2), max_rps)
    if high is not None:
        return None if high <= 1 else max(1, round(high / 2))
    return min(start_rps, max_rps)


def _rounds(low: float | None, high: float | None, max_rps: int, start_rps: int, precision: float) -> tuple[int, int]:
    """Fewest and most experiments until the search stops, over every pass/fail sequence."""
    rate = _next_rate(low, high, max_rps, start_rps, precision)
    if rate is None or rate < 1 or rate in (low, high):  # no new rate to try: the search cannot progress
        return 0, 0
    passed = _rounds(rate, high, max_rps, start_rps, precision)
    failed = _rounds(low, rate, max_rps, start_rps, precision)
    return 1 + min(passed[0], failed[0]), 1 + max(passed[1], failed[1])


def remaining_rounds(context: PlanningContext, start_rps: int, precision: float) -> tuple[int, int]:
    spec = context.campaign_spec
    passes, fails = measured_bounds(context.history)
    if getattr(spec.objective.type, "value", spec.objective.type) == "performance_characterization":
        return (0, 0) if passes or fails else (1, 1)
    low = max(passes) if passes else None
    above = [f for f in fails if low is None or f > low]  # the planner ignores failures below the highest pass
    high = min(above) if above else None
    return _rounds(low, high, spec.constraints.execution.max_rps, start_rps, precision)


def _usd(value: float) -> str:
    return f"${value:.2f}" if value >= 1 else f"${value:.3f}"


@dataclass(frozen=True)
class BudgetForecast:
    min_experiments: int
    max_experiments: int
    seconds_per_experiment: int
    cost_per_experiment_usd: float
    spent_usd: float           # campaign budget minus what remains
    remaining: RemainingBudget

    @property
    def min_cost_usd(self) -> float:
        return self.min_experiments * self.cost_per_experiment_usd

    @property
    def max_cost_usd(self) -> float:
        return self.max_experiments * self.cost_per_experiment_usd

    @property
    def shortages(self) -> list[str]:
        """Remaining budgets that cannot cover even the fewest experiments the objective needs."""
        need, left = self.min_experiments, self.remaining
        out = []
        if need > left.experiments:
            out.append(f"{need} experiments (only {left.experiments} left)")
        if need * self.seconds_per_experiment > left.runtime_seconds:
            out.append(f"{need * self.seconds_per_experiment}s of runtime (only {left.runtime_seconds}s left)")
        if self.min_cost_usd > left.cost_usd + _EPSILON:
            out.append(f"{_usd(self.min_cost_usd)} (only {_usd(left.cost_usd)} left, "
                       f"about {_usd(self.min_cost_usd - left.cost_usd)} more)")
        return out

    @property
    def fits(self) -> bool:
        return not self.shortages

    def summary(self) -> str:
        span = (f"{self.min_experiments}" if self.min_experiments == self.max_experiments
                else f"{self.min_experiments}-{self.max_experiments}")
        cost = (_usd(self.min_cost_usd) if self.min_experiments == self.max_experiments
                else f"{_usd(self.min_cost_usd)}-{_usd(self.max_cost_usd)}")
        noun = "experiment" if self.max_experiments == 1 else "experiments"
        return (f"Budget forecast: {span} more {noun} of {self.seconds_per_experiment}s, about {cost} "
                f"(ATLAS accounting estimate, assuming each run gives valid results; not a GCP bill); "
                f"spent {_usd(self.spent_usd)}, {_usd(self.remaining.cost_usd)} left")

    def shortfall(self) -> str:
        return (f"Even the best case needs {'; '.join(self.shortages)}. "
                "Not starting a search this budget cannot finish; raise the budget and start a new test.")


def forecast_budget(
    context: PlanningContext, seconds_per_experiment: int, *, start_rps: int, precision: float
) -> BudgetForecast:
    """Forecast the experiments, runtime and cost the objective still needs against the remaining budget."""
    low, high = remaining_rounds(context, start_rps, precision)
    total = context.campaign_spec.constraints.budget.max_cost_usd
    return BudgetForecast(
        min_experiments=low,
        max_experiments=high,
        seconds_per_experiment=seconds_per_experiment,
        cost_per_experiment_usd=seconds_per_experiment * COST_PER_SECOND_USD,
        spent_usd=max(0.0, total - context.remaining_budget.cost_usd),
        remaining=context.remaining_budget,
    )
