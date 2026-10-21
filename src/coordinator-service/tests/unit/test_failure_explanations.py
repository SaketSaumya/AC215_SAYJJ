from atlas_coordinator.api.failures import campaign_failure
from atlas_coordinator.workflow.models import CampaignRecord, RoundState, SpecVersion
from atlas_coordinator.workflow.phases import Phase, Status, StopReason


def failed(**kwargs):
    return CampaignRecord(owner_id="u", status=Status.FAILED, phase=Phase.DONE, stop_reason=StopReason.FAILURE, **kwargs)


def test_deployment_reason_survives_deleted_worker_result_and_record_roundtrip():
    record = failed(round=RoundState(iteration=1, provisioning="FAILED", provisioning_error="readiness timed out",
                                    deployment={"status": "DELETED"}, deployment_cleaned=True))
    restored = CampaignRecord.model_validate_json(record.model_dump_json())
    assert campaign_failure(restored) == {"stage": "Service setup", "reason": "readiness timed out"}


def test_old_records_use_available_proposal_reason_and_honest_fallback():
    record = failed(round=RoundState(iteration=1, provisioning="FAILED", provisioning_proposal={"reason":"Invalid manifest"}))
    assert campaign_failure(record)["reason"] == "Invalid manifest"
    record.round.provisioning_proposal = None
    assert "No detailed reason" in campaign_failure(record)["reason"]


def test_recovered_failure_does_not_override_success_or_cancellation():
    record = failed(last_error="old timeout", rounds=[RoundState(iteration=1, provisioning="FAILED", provisioning_error="old error")])
    for status, reason in [(Status.FINISHED, StopReason.OBJECTIVE_REACHED), (Status.FINISHED, StopReason.BUDGET_EXHAUSTED), (Status.CANCELLED, StopReason.CANCELLED)]:
        record.status, record.stop_reason = status, reason
        assert campaign_failure(record) is None


def test_planner_cause_and_validation_issues_are_exposed():
    record = failed(round=RoundState(iteration=1, planning="STOPPED"), planning_results=[{"type":"STOP", "justification":{"rationale":"HTTP 401 at every rate"}}])
    assert campaign_failure(record)["reason"] == "HTTP 401 at every rate"
    record.stop_reason = StopReason.REQUEST_REJECTED
    record.spec_versions = [SpecVersion(version=1, specs=[], validation={"issues":[{"message":"Budget exceeds the limit"}]})]
    assert campaign_failure(record) == {"stage":"Request", "reason":"Budget exceeds the limit"}
