import json
from types import SimpleNamespace

import pytest

from extraction.prepare import prepare
from extraction.release import LIMITS, promote, validate_metrics


def test_generated_data_is_repeatable_and_disjoint(tmp_path):
    first = prepare(tmp_path / "a")
    second = prepare(tmp_path / "b")
    assert first == second
    from extraction import prompts
    for line in (tmp_path / "a" / "train.jsonl").read_text().splitlines():
        row = json.loads(line)
        assert json.dumps(row["draft"]) == json.dumps(prompts.in_training_order(row["draft"]))
    assert first["counts"] == {"train": 1600, "val": 200, "test": 250}


def test_supplied_data_leakage_rejected_before_output(tmp_path):
    source = tmp_path / "input"
    source.mkdir()
    row = {"draft": {}, "questions": [], "message": "same", "output": {}}
    for split in ("train", "val", "test"):
        (source / f"{split}.jsonl").write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="leaks"):
        prepare(tmp_path / "out", source)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("bad", [None, True, float("nan"), float("inf"), -1, 0.94, 1.01])
def test_metric_gate_fails_closed(bad):
    metrics = {name: high for name, (_, high) in LIMITS.items()}
    metrics["test/field_f1"] = bad
    with pytest.raises(ValueError):
        validate_metrics(metrics)


def test_metric_boundaries_pass():
    validate_metrics({"test/field_f1": 0.95, "test/valid_json_rate": 0.99, "test/invented_field_rate": 0.15})


class Endpoint:
    resource_name = "projects/test/locations/test/endpoints/1"

    def __init__(self):
        self.traffic_split = {"old": 100}
        self.ids = ["old"]
        self.valid = True
        self.removed = []

    def list_models(self):
        return [SimpleNamespace(id=i) for i in self.ids]

    def predict(self, **kwargs):
        assert "old" in self.ids  # old serving model is retained until candidate verification
        return SimpleNamespace(deployed_model_id="new", predictions=[{"valid_json": self.valid}])

    def update(self, traffic_split):
        self.traffic_split = traffic_split

    def undeploy(self, model_id):
        self.ids.remove(model_id)
        self.removed.append(model_id)


class Model:
    resource_name = "models/2"

    def __init__(self, ambiguous=False):
        self.ambiguous = ambiguous
        self.calls = 0

    def deploy(self, endpoint, **kwargs):
        self.calls += 1
        endpoint.ids.append("new")
        endpoint.traffic_split = {"new": 100}
        if self.ambiguous:
            raise TimeoutError("ambiguous")


def test_promotes_then_removes_old_model(tmp_path):
    endpoint = Endpoint()
    promote(Model(), endpoint, {"machine_type": "test"}, tmp_path, {})
    assert endpoint.ids == ["new"] and endpoint.removed == ["old"]


@pytest.mark.parametrize("ambiguous", [True, False])
def test_failed_candidate_restores_old_traffic_without_redeploy(tmp_path, ambiguous):
    endpoint = Endpoint()
    endpoint.valid = False
    model = Model(ambiguous)
    with pytest.raises((TimeoutError, RuntimeError)):
        promote(model, endpoint, {"machine_type": "test"}, tmp_path, {})
    assert model.calls == 1
    assert endpoint.traffic_split == {"old": 100} and endpoint.ids == ["old"]
    assert (tmp_path / "model-outcome.txt").read_text() == "failed_but_recovered\n"


def test_restore_failure_is_not_reported_as_recovered(tmp_path):
    endpoint = Endpoint()
    endpoint.valid = False

    def fail_restore(**kwargs):
        raise RuntimeError("access lost")

    endpoint.update = fail_restore
    with pytest.raises(RuntimeError, match="access lost"):
        promote(Model(), endpoint, {"machine_type": "test"}, tmp_path, {})
    assert (tmp_path / "model-outcome.txt").read_text() == "rollback_failed\n"
    assert "old" in endpoint.ids  # retain recovery resources


def test_custom_traffic_split_is_not_overwritten(tmp_path):
    endpoint = Endpoint()
    endpoint.traffic_split = {"old": 50, "other": 50}
    model = Model()
    with pytest.raises(ValueError, match="traffic split"):
        promote(model, endpoint, {"machine_type": "test"}, tmp_path, {})
    assert model.calls == 0


def test_failed_training_pipeline_blocks_release():
    from extraction.release import wait_pipeline
    job = SimpleNamespace(state=SimpleNamespace(name="PIPELINE_STATE_FAILED"))
    with pytest.raises(RuntimeError, match="FAILED"):
        wait_pipeline(job)


def test_training_deadline_requests_cancellation():
    from extraction.release import wait_pipeline
    cancelled = []
    job = SimpleNamespace(cancel=lambda: cancelled.append(True))
    with pytest.raises(TimeoutError):
        wait_pipeline(job, timeout=0)
    assert cancelled == [True]


def test_unobserved_ambiguous_deploy_requires_operator_reconciliation(tmp_path):
    endpoint = Endpoint()
    model = Model()

    def unknown(**kwargs):
        raise TimeoutError("operation may still be queued")

    model.deploy = unknown
    with pytest.raises(RuntimeError, match="completion is unknown"):
        promote(model, endpoint, {"machine_type": "test"}, tmp_path, {})
    assert endpoint.ids == ["old"]
    assert (tmp_path / "model-outcome.txt").read_text() == "rollback_failed\n"
