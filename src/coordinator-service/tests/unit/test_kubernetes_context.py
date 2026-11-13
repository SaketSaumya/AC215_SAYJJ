"""The coordinator supplies infrastructure settings; the agent does not pick a cluster."""
from types import SimpleNamespace

from atlas_coordinator.config import Settings
from atlas_coordinator.workflow.engine import Engine


def test_coordinator_selects_backend_and_namespace(execution_input):
    engine = object.__new__(Engine)
    engine.settings = Settings(provisioning_backend="kubernetes", target_namespace="atlas-targets")
    context = engine._provisioning_context(
        SimpleNamespace(id="campaign-1", spec=execution_input.campaign_spec.model_dump(mode="json")),
        SimpleNamespace(deployment_id="deployment-1", service={"cpu": .5, "memory_mb": 1024}),
    )
    assert context.backend == "kubernetes" and context.namespace == "atlas-targets"
    assert context.service.cpu == .5 and context.service.memory_mb == 1024
