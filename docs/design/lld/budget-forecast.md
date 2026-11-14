# Budget analysis and forecasting

Code: `src/agents-service/atlas_agents/planning/forecast.py`; used by
`RuleBasedPlanningBackend` in `src/agents-service/atlas_agents/runtime/rules.py`.

## Problem

A campaign runs experiments round by round until it reaches its objective or runs out of budget. Without a
forecast, the planner keeps proposing experiments until the money runs out, even when the remaining budget cannot
possibly finish the search. That spends the user's budget without giving them an answer.

## Where each budget check lives

| Stage | Check | Why here |
|---|---|---|
| Request Validator (`BUDGET_INFEASIBLE`) | The budget cannot cover even one experiment | Cheap and deterministic. Nothing has run yet, so this stage cannot forecast a search. |
| **Planning (this component)** | Before anything is measured: the budget cannot cover even the **fewest** experiments the objective needs. Every round: the forecast is added to the proposal | Only planning knows the search strategy and the evidence so far. |
| Policy Validator | Hard per-experiment limits and budget reservation | Unchanged. |

The planner decides, as Saket proposed: when the budget is not enough, it stops and tells the user what is
missing. It does not send the request back to Request Understanding.

## How the forecast works

The rule-based capacity search is deterministic: it starts at `start_rps`, doubles the rate while the SLO passes
(capped at `max_rps`), and then bisects between the highest passing rate and the lowest failing rate until the gap
is within `precision` (10%). The next rate depends only on the measured bounds and on whether each future
experiment passes. The forecast therefore explores both outcomes of every future experiment (a small tree: about
2^9 paths for `max_rps` 1000) and returns the **fewest** and the **most** experiments the search can still take. A characterization
objective needs exactly one measurement.

- **Analysis:** spent = campaign `max_cost_usd` minus the remaining `cost_usd`.
- **Forecast:** experiments × (warm-up + measurement seconds) × `COST_PER_SECOND_USD`, which is the same charge the
  Coordinator applies. Experiments are priced at the planner's usual length, even when the current one is cut short
  to fit the runtime left.
- **Decision:** while nothing has been measured yet (no VALID result with an SLO outcome), if even the best case exceeds the remaining experiments, runtime or
  money, the planner returns `STOP` / `BUDGET_EXHAUSTED`. The rationale states each shortfall, for example
  `5 experiments (only 3 left)` or `about $0.05 more`. Otherwise it proposes the experiment and adds the forecast
  to the rationale, for example
  `Budget forecast: 5-9 more experiments of 25s, about $0.125-$0.225; spent $0.00, $5.00 left`.

## When the planner stops

- **Only when the best case does not fit.** Stopping whenever the worst case might not fit would refuse many
  searches that would actually finish.
- **Only before anything is measured.** Rejected proposals and failed runs leave no bounds, so they do not count. At that point little or nothing has been spent, and the user can raise the budget
  and start again. Once evidence exists, every further experiment still narrows the capacity range, for example
  from 400-800 rps to 500-600 rps. Stopping then would waste that progress, so the planner continues, and the
  Coordinator's budget charge ends the campaign when the money runs out.

## Limits

- The Request Validator still accepts capacity requests with fewer experiments than the search needs (it only
  checks that one experiment fits), and the target is deployed in parallel with the first planning call. Such a
  campaign deploys and is then stopped by the planner. Moving the minimum-experiments check into validation would
  catch this earlier, but the harness cannot import agents code, so it needs a shared helper in `atlas_contracts`.

- The runtime check is deliberately conservative. The planner can shorten the last experiment to as little as one
  second of measurement to fit the runtime left, but the forecast counts every experiment at full length. A
  search that only finishes with such a shortened run would end on an unreliable measurement, so the check
  stops it at the start instead.

- The forecast assumes every experiment yields VALID evidence. Retries, PARTIAL evidence and rates rejected by
  the Policy Validator add experiments, so the real number of experiments can exceed `max`. The Coordinator's
  budget charge still bounds total spend.
- `COST_PER_SECOND_USD` is still the flat placeholder rate from the contracts. Pricing by the k6 Job's and the
  target's CPU and memory would change only the cost per experiment, not the forecast logic.
- The Gemini planner (`ATLAS_PLANNING=gemini`) does not call the forecast yet. It currently plans
  characterization only, which needs one experiment, and that is covered by the existing remaining-budget checks.
  Before Gemini plans multi-round searches, pass the forecast into its context.
- Verified by `src/agents-service/tests/unit/test_budget_forecast.py`. For services with capacities from 0 to 5000
  rps, the test runs the real planner and checks that the number of experiments it actually needs always falls
  within every forecast's [min, max] range.
