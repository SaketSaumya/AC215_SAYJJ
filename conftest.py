"""Local source-layout imports until per-service packaging is established."""
from pathlib import Path
import pytest
import sys


ROOT = Path(__file__).parent
for path in ("shared/contracts", "src/agents-service", "src/harness-service"):
    sys.path.insert(0, str(ROOT / path))

@pytest.fixture
def execution_input():
    from atlas_contracts.execution import ExecutionInput

    return ExecutionInput.model_validate({
        "campaign_id": "campaign-1",
        "experiment_id": "experiment-1",
        "run_id": "run-1",
        "campaign_spec": {
            "target": {
                "type": "docker_image",
                "image": "nginx:alpine",
                "port": 80,
            },
            "objective": {
                "type": "performance_characterization",
            },
            "workload": {
                "method": "GET",
                "path": "/",
                "target_rps": 100,
            },
            "constraints": {
                "budget": {
                    "max_experiments": 3,
                    "max_total_runtime_sec": 300,
                    "max_cost_usd": 5,
                },
                "execution": {
                    "max_rps": 200,
                    "max_concurrency": 20,
                    "max_experiment_duration_sec": 120,
                },
            },
        },
        "experiment_spec": {
            "load": {
                "rate_rps": 100,
                "duration_seconds": 60,
                "warmup_seconds": 10,
                "pre_allocated_vus": 10,
                "max_vus": 20,
            },
            "hypothesis": "Measure performance at 100 RPS.",
        },
        "deployment": {
            "campaign_id": "campaign-1",
            "deployment_id": "deployment-1",
            "status": "READY",
            "project_name": "atlas-test",
            "service_name": "target-test",
            "container_ids": ["test-container-id"],
            "service_endpoint": "http://target-test:80",
            "host_endpoint": "http://127.0.0.1:18080",
        },
    })
