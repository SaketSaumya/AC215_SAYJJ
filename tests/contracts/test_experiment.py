"""The planner's proposal must survive transport and reject ambiguous inputs."""

import pytest
from pydantic import ValidationError

from atlas_contracts.experiment import ExperimentSpec


EXAMPLE = {
    "load": {
        "executor": "constant-arrival-rate",
        "rate_rps": 100,
        "duration_seconds": 60,
        "warmup_seconds": 10,
        "pre_allocated_vus": 10,
        "max_vus": 20,
    },
    "hypothesis": "Measure latency and error rate at the user's requested 100 RPS.",
}


def test_lld_example_survives_json_handoff():
    spec = ExperimentSpec.model_validate(EXAMPLE)
    assert ExperimentSpec.model_validate_json(spec.model_dump_json()) == spec
    assert spec.load.total_duration_seconds == 70
    assert "total_duration_seconds" not in spec.model_dump()["load"]


@pytest.mark.parametrize("field,value", [
    ("rate_rps", 0), ("rate_rps", -1), ("rate_rps", 0.5),
    ("rate_rps", float("nan")), ("rate_rps", float("inf")),
    ("rate_rps", True), ("rate_rps", "100"),
    ("duration_seconds", 0), ("duration_seconds", 1.5),
    ("warmup_seconds", -1), ("warmup_seconds", False),
    ("pre_allocated_vus", 0), ("max_vus", 0),
    ("pre_allocated_vus", 21), ("executor", "ramping-arrival-rate"),
])
def test_unsupported_or_ambiguous_load_is_rejected(field, value):
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate({**EXAMPLE, "load": {**EXAMPLE["load"], field: value}})


def test_zero_warmup_and_equal_vu_limits_are_allowed():
    load = {**EXAMPLE["load"], "warmup_seconds": 0, "pre_allocated_vus": 20}
    spec = ExperimentSpec.model_validate({**EXAMPLE, "load": load})
    assert spec.load.total_duration_seconds == 60


def test_only_documented_defaults_are_applied():
    load = {k: v for k, v in EXAMPLE["load"].items() if k not in {"executor", "warmup_seconds"}}
    spec = ExperimentSpec.model_validate({**EXAMPLE, "load": load})
    assert spec.load.executor == "constant-arrival-rate"
    assert spec.load.warmup_seconds == 10
    for required in ("rate_rps", "duration_seconds", "pre_allocated_vus", "max_vus"):
        with pytest.raises(ValidationError):
            ExperimentSpec.model_validate({**EXAMPLE, "load": {k: v for k, v in load.items() if k != required}})


@pytest.mark.parametrize("hypothesis", ["", " \n\t"])
def test_missing_experiment_purpose_is_rejected(hypothesis):
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate({**EXAMPLE, "hypothesis": hypothesis})


@pytest.mark.parametrize("extra", ["target", "workload", "service_change", "authorization"])
def test_proposal_cannot_override_external_context(extra):
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate({**EXAMPLE, extra: {}})


def test_unknown_load_setting_is_rejected():
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate({**EXAMPLE, "load": {**EXAMPLE["load"], "stages": []}})
