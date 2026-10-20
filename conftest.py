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


@pytest.fixture
def image_archive(tmp_path):
    """Structurally complete archive for validation tests; real execution tests use docker save."""
    import gzip
    import hashlib
    import io
    import json
    import tarfile

    def build(*, compressed=False, mutate=None):
        def tar_bytes(entries):
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w") as tar:
                for name, content in entries.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(content)
                    tar.addfile(info, io.BytesIO(content))
            return buffer.getvalue()
        layer = tar_bytes({"hello": b"fixture filesystem data" * 2000})
        config = json.dumps({"architecture": "amd64", "os": "linux", "config": {"Cmd": ["/hello"]},
                             "rootfs": {"type": "layers", "diff_ids": ["sha256:" + hashlib.sha256(layer).hexdigest()]}}).encode()
        stored_layer = gzip.compress(layer) if compressed else layer
        config_name = hashlib.sha256(config).hexdigest() + ".json"
        layer_name = "blobs/sha256/" + hashlib.sha256(stored_layer).hexdigest() if compressed else "layer.tar"
        entries = {config_name: config, layer_name: stored_layer,
                   "manifest.json": json.dumps([{"Config": config_name, "RepoTags": ["unrelated:latest"], "Layers": [layer_name]}]).encode()}
        if mutate:
            mutate(entries)
        path = tmp_path / "fixture-image.tar"
        path.write_bytes(tar_bytes(entries))
        return path
    return build
