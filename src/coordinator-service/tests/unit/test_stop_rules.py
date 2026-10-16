"""Stop or continue rules (workflow.md §6)."""

from atlas_coordinator.clients.stubs import DEFAULT_SPEC
from atlas_coordinator.config import Settings
from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.models import CampaignRecord, ExperimentRecord, RoundState, SpecVersion
from atlas_coordinator.workflow.stop import evaluate_stop

SETTINGS = Settings(_env_file=None)


def _record(rates_and_results=()) -> CampaignRecord:
    record = CampaignRecord(
        owner_id="u",
        spec_versions=[SpecVersion(version=1, specs=[DEFAULT_SPEC])],
        approved_spec_version=1,
        remaining_budget={"experiments": 5, "runtime_seconds": 600, "cost_usd": 1.0},
    )
    for i, (rate, passed) in enumerate(rates_and_results, start=1):
        evidence = {
            "offered_rps": rate,
            "quality": {"status": "VALID"},
            "slo_results": [{"status": "PASS" if passed else "FAIL"}],
        }
        experiment = ExperimentRecord(iteration=i, spec={"load": {"rate_rps": rate}}, evidence=evidence)
        record.experiments[experiment.id] = experiment
    return record


def test_continue_without_enough_evidence():
    assert evaluate_stop(_record([(100, True)]), SETTINGS)["decision"] == "CONTINUE"


def test_precision_reached_stops_with_objective_reached():
    decision = evaluate_stop(_record([(100, True), (300, True), (350, False), (320, True), (330, False)]), SETTINGS)
    assert decision["decision"] == "STOP" and decision["reason"] == "OBJECTIVE_REACHED"


def test_cancellation_comes_first():
    record = _record([(100, True), (300, True), (310, False)])
    record.stop_requested_at = utcnow()
    assert evaluate_stop(record, SETTINGS)["reason"] == "CANCELLED"


def test_repeated_failures_stop_with_failure():
    record = _record()
    record.consecutive_failed_experiments = SETTINGS.max_failed_experiments_in_a_row
    assert evaluate_stop(record, SETTINGS)["reason"] == "FAILURE"


def test_budget_exhausted():
    record = _record([(100, True)])
    record.remaining_budget["experiments"] = 0
    assert evaluate_stop(record, SETTINGS)["reason"] == "BUDGET_EXHAUSTED"


def test_planner_objective_reached_needs_the_precision_rule_for_capacity():
    record = _record([(100, True), (400, False)])  # interval far too wide
    record.round = RoundState(iteration=2, planning="STOPPED", planner_stop_reason="OBJECTIVE_REACHED")
    assert evaluate_stop(record, SETTINGS)["reason"] == "INSUFFICIENT_INFORMATION"


def test_budget_exhausted_by_cost():
    record = _record([(100, True)])
    record.remaining_budget["cost_usd"] = 0
    assert evaluate_stop(record, SETTINGS)["reason"] == "BUDGET_EXHAUSTED"


def test_characterization_stops_once_the_requested_load_is_measured():
    record = _record([(150, True)])
    spec = {
        **DEFAULT_SPEC,
        "objective": {"type": "performance_characterization"},
        "workload": {"method": "GET", "path": "/", "target_rps": 150},
    }
    record.spec_versions = [SpecVersion(version=1, specs=[spec])]
    assert evaluate_stop(record, SETTINGS)["reason"] == "OBJECTIVE_REACHED"
