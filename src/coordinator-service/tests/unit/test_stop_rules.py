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


def characterization_record(quality="PARTIAL", achieved=3021.7):
    record = _record([(5000, True)])
    record.spec_versions = [SpecVersion(version=1, specs=[{
        **DEFAULT_SPEC, "objective": {"type": "performance_characterization"},
        "workload": {"method": "GET", "path": "/api/doughs", "target_rps": 5000},
    }])]
    next(iter(record.experiments.values())).evidence.update(
        quality={"status": quality}, achieved_rps=achieved)
    return record


def test_partial_success_does_not_establish_target_or_capacity():
    from atlas_coordinator.workflow.estimate import compute_estimate
    record = characterization_record()
    assert evaluate_stop(record, SETTINGS)["reason"] == "INSUFFICIENT_INFORMATION"
    assert compute_estimate(record)["capacity"]["lower_rps"] is None
    assert compute_estimate(record)["capacity"]["valid_experiments"] == 0


def test_valid_flag_cannot_override_under_delivery():
    assert evaluate_stop(characterization_record("VALID"), SETTINGS)["reason"] == "INSUFFICIENT_INFORMATION"
    assert evaluate_stop(characterization_record("VALID", 5000), SETTINGS)["reason"] == "OBJECTIVE_REACHED"


def test_partial_failure_does_not_create_upper_bound():
    from atlas_coordinator.workflow.estimate import compute_estimate
    record = _record([(1000, True), (5000, False)])
    list(record.experiments.values())[-1].evidence["quality"] = {"status": "PARTIAL"}
    cap = compute_estimate(record)["capacity"]
    assert cap["lower_rps"] == 1000
    assert cap["upper_rps"] is None


def test_characterization_planner_cannot_claim_unmeasured_success():
    record = characterization_record()
    record.experiments = {}
    record.round = RoundState(iteration=1, planning="STOPPED", planner_stop_reason="OBJECTIVE_REACHED")
    assert evaluate_stop(record, SETTINGS)["reason"] == "INSUFFICIENT_INFORMATION"


def test_old_false_success_is_corrected_on_read_without_mutation():
    from atlas_coordinator.api.views import campaign_summary
    from atlas_coordinator.workflow.report import build_report
    from atlas_coordinator.workflow.phases import Status, StopReason
    record = characterization_record()
    record.status = Status.FINISHED
    record.stop_reason = StopReason.OBJECTIVE_REACHED
    view = campaign_summary(record)
    assert view["stop_reason"] == "INSUFFICIENT_INFORMATION"
    assert view["health"] == "amber"
    assert view["headline"] is None
    report = build_report(record)
    assert report["stop_reason"] == "INSUFFICIENT_INFORMATION"
    assert report["estimate"]["capacity"]["lower_rps"] is None
    assert record.stop_reason == StopReason.OBJECTIVE_REACHED  # historical audit untouched


def test_legacy_stop_decision_is_corrected_without_overwriting_audit():
    from atlas_coordinator.workflow.estimate import reported_stop_decisions
    from atlas_coordinator.workflow.phases import StopReason
    record = characterization_record()
    record.stop_reason = StopReason.OBJECTIVE_REACHED
    record.stop_decisions = [{"reason": "OBJECTIVE_REACHED", "decision": "STOP"}]
    assert reported_stop_decisions(record)[-1]["reason"] == "INSUFFICIENT_INFORMATION"
    assert record.stop_decisions[-1]["reason"] == "OBJECTIVE_REACHED"


def test_validator_clarification_preserves_shared_form_settings():
    from atlas_coordinator.workflow.engine import _draft_from
    record = _record()
    record.draft = {"shared_settings": {"slo": {"p95_latency_ms": 100}},
                    "form_values": {"shared.slo.p95_latency_ms": 100, "total_budget_usd": 20}}
    draft = _draft_from(record, record.spec_versions[0])
    assert draft.shared_settings == {"slo": {"p95_latency_ms": 100}}
    assert draft.form_values["total_budget_usd"] == 20
