import pytest
from pydantic import ValidationError

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.request import (
    CampaignRequest, CampaignValidationResult, FieldSource, IssueCode, RequestDraft,
    RequestUnderstandingResult, UnderstandingStatus, ValidationIssue, ValidationStatus,
)

LLD_EXAMPLE = {
    "target": {"type": "endpoint", "url": "https://shop.example.com"},
    "objective": {"type": "capacity_estimation"},
    "slo": {"p99_latency_ms": 200, "max_error_rate": 0.01},
    "workload": {"method": "POST", "path": "/order", "body": {"item_id": 1, "qty": 1}},
    "constraints": {
        "budget": {"max_experiments": 10, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
        "execution": {"max_rps": 5000, "max_concurrency": 500, "max_experiment_duration_sec": 300},
    },
    "notes": "",
}


def test_lld_example_parses_and_round_trips():
    spec = CampaignSpec.model_validate(LLD_EXAMPLE)
    assert spec.objective.type.value == "capacity_estimation"
    assert CampaignSpec.model_validate_json(spec.model_dump_json()) == spec


def test_unknown_field_is_rejected():
    bad = {**LLD_EXAMPLE, "surprise": 1}
    with pytest.raises(ValidationError):
        CampaignSpec.model_validate(bad)


def test_request_needs_intent_or_spec():
    with pytest.raises(ValidationError):
        CampaignRequest(request_id="r1", user_id="u1", session_id="s1")
    CampaignRequest(request_id="r1", user_id="u1", session_id="s1", intent="test my shop")


def test_result_shape_matches_status():
    with pytest.raises(ValidationError):
        RequestUnderstandingResult(request_id="r1", status=UnderstandingStatus.RESOLVED)
    RequestUnderstandingResult(
        request_id="r1", status=UnderstandingStatus.INCOMPLETE,
        missing_fields=["workload.path"], clarification_questions=["Which path should we load?"],
        draft=RequestDraft(session_id="s1"),
    )


def test_resolved_needs_specs_and_total_budget():
    spec = CampaignSpec.model_validate(LLD_EXAMPLE)
    with pytest.raises(ValidationError):
        RequestUnderstandingResult(request_id="r1", status=UnderstandingStatus.RESOLVED, specs=[spec])
    with pytest.raises(ValidationError):
        RequestUnderstandingResult(request_id="r1", status=UnderstandingStatus.RESOLVED,
                                   specs=[], total_budget_usd=5)
    RequestUnderstandingResult(request_id="r1", status=UnderstandingStatus.RESOLVED,
                               specs=[spec, spec], total_budget_usd=10)


def test_incomplete_requires_draft():
    with pytest.raises(ValidationError):
        RequestUnderstandingResult(
            request_id="r1", status=UnderstandingStatus.INCOMPLETE,
            clarification_questions=["Which path should we load?"],
        )


def test_request_with_draft_round_trips():
    draft = RequestDraft(
        session_id="s1",
        target={"type": "endpoint", "url": "http://quickpizza:3333"},
        specs=[{"objective": {"type": "performance_characterization"}, "workload": {"target_rps": 10}},
               {"objective": {"type": "capacity_estimation"}, "slo": {"p99_latency_ms": 200}}],
        total_budget_usd=5,
        field_sources={"target.url": FieldSource.USER, "specs[1].slo.p99_latency_ms": FieldSource.USER,
                       "total_budget_usd": FieldSource.DEFAULT},
        missing_fields=["specs[0].workload.path", "specs[1].workload.path"],
        questions=["Which path should we load?"],
        round=1,
    )
    req = CampaignRequest(request_id="r2", user_id="u1", session_id="s1", intent="/order", draft=draft)
    assert CampaignRequest.model_validate_json(req.model_dump_json()) == req


def test_validation_status_precedence():
    blocked = ValidationIssue(code=IssueCode.SLO_REQUIRED, message="add an SLO")
    rejected = ValidationIssue(code=IssueCode.NOT_AUTHORIZED, message="not your image")
    assert CampaignValidationResult.status_for([]) is ValidationStatus.ACCEPTED
    assert CampaignValidationResult.status_for([blocked]) is ValidationStatus.BLOCKED
    assert CampaignValidationResult.status_for([blocked, rejected]) is ValidationStatus.REJECTED

def test_upload_on_a_docker_image_target():
    target = {"type": "docker_image", "port": 8080, "upload": {"kind": "dockerfile_zip", "path": "/u/s.zip"}}
    spec = CampaignSpec.model_validate({**LLD_EXAMPLE, "target": target})
    assert CampaignSpec.model_validate_json(spec.model_dump_json()) == spec
    for bad in ({"kind": "exe", "path": "/u/x"}, {"kind": "image_tar", "path": ""}):
        with pytest.raises(ValidationError):
            CampaignSpec.model_validate({**LLD_EXAMPLE, "target": {**target, "upload": bad}})


def test_request_upload_round_trips():
    req = CampaignRequest(request_id="r", user_id="u", session_id="s", intent="test my image",
                          upload={"kind": "image_tar", "path": "/data/uploads/s/image.tar"})
    assert CampaignRequest.model_validate_json(req.model_dump_json()) == req
