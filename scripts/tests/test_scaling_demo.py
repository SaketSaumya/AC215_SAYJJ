import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("scaling_demo", Path(__file__).parents[1] / "ci/scaling_demo.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Fake(module.Demo):
    def __init__(self, output, fail=False):
        super().__init__("test-context", output)
        self.replicas = 1
        self.scales = []
        self.fail = fail

    def command(self, *args):
        return '{"items": []}'

    def deployment(self):
        return {"metadata": {"uid": "one", "generation": 1, "resourceVersion": "1"},
                "spec": {"replicas": self.replicas},
                "status": {"observedGeneration": 1, "replicas": self.replicas,
                           "readyReplicas": self.replicas, "availableReplicas": self.replicas,
                           "updatedReplicas": self.replicas}}

    def scale(self, current, target, version):
        assert current == self.replicas
        self.scales.append((current, target))
        self.replicas = target
        if self.fail and target == 2:
            raise TimeoutError("ambiguous write")


def test_plan_does_not_mutate(tmp_path):
    demo = Fake(tmp_path)
    demo.run()
    assert demo.scales == []


def test_scales_up_and_restores_original(tmp_path):
    demo = Fake(tmp_path)
    demo.run(True)
    assert demo.scales == [(1, 2), (2, 1)]
    assert demo.replicas == 1
    assert '"event": "success"' in (tmp_path / "scaling.jsonl").read_text()


def test_ambiguous_scale_failure_still_restores(tmp_path):
    demo = Fake(tmp_path, fail=True)
    with pytest.raises(TimeoutError):
        demo.run(True)
    assert demo.replicas == 1
    assert '"event": "success"' not in (tmp_path / "scaling.jsonl").read_text()


def test_autoscaler_blocks_manual_change(tmp_path):
    demo = Fake(tmp_path)
    demo.command = lambda *args: '{"items": [{"spec": {"scaleTargetRef": {"name": "atlas-frontend"}}}]}'
    with pytest.raises(RuntimeError, match="HPA"):
        demo.run(True)
    assert not demo.scales


def test_unready_deployment_blocks_change(tmp_path):
    demo = Fake(tmp_path)
    demo.ready = lambda *args: False
    with pytest.raises(RuntimeError, match="settled"):
        demo.run(True)
    assert not demo.scales
