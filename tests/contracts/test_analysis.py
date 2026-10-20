"""The same analysis wire contract is used by Coordinator and agents-service."""

import pytest
from pydantic import ValidationError

from atlas_contracts.analysis import AnalysisContent, AnalysisContext, AnalysisResult


def test_existing_reply_shape_roundtrips_without_losing_optional_metadata():
    result = AnalysisResult.model_validate(
        {
            "feedback": {"findings": ["A measured observation."], "hypotheses": [], "recommendations": []},
            "referenced_experiment_ids": ["e1"],
            "uncertainties": [],
            "confidence_note": "extension",
        }
    )
    assert AnalysisResult.model_validate_json(result.model_dump_json()) == result
    assert result.model_dump()["confidence_note"] == "extension"


def test_model_cannot_assign_execution_or_analysis_status():
    with pytest.raises(ValidationError):
        AnalysisContent.model_validate({"feedback": {}, "status": "SUCCEEDED", "run_id": "invented"})


@pytest.mark.parametrize("value", ["", "   ", 123])
def test_generated_findings_must_be_nonempty_strings(value):
    with pytest.raises(ValidationError):
        AnalysisContent.model_validate({"feedback": {"findings": [value]}})


def test_context_requires_campaign_spec():
    with pytest.raises(ValidationError):
        AnalysisContext.model_validate({"campaign_id": "c", "latest_evidence": {}})
