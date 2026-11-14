from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from atlas_contracts.execution import (
    ExecutionInput,
    ExecutionRecord,
    RawExecutionResults,
)


@pytest.fixture
def execution_input():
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


def test_execution_input_json_roundtrip(execution_input):
    restored = ExecutionInput.model_validate_json(
        execution_input.model_dump_json()
    )
    assert restored == execution_input


def test_foreign_campaign_deployment_is_rejected(execution_input):
    data = execution_input.model_dump()
    data["deployment"]["campaign_id"] = "another-campaign"

    with pytest.raises(
        ValidationError,
        match="Deployment belongs to another campaign",
    ):
        ExecutionInput.model_validate(data)


def test_not_ready_deployment_is_rejected(execution_input):
    data = execution_input.model_dump()
    data["deployment"].update({
        "status": "DEPLOYING",
        "container_ids": [],
        "service_endpoint": None,
        "host_endpoint": None,
    })

    with pytest.raises(
        ValidationError,
        match="Execution requires a READY deployment",
    ):
        ExecutionInput.model_validate(data)


@pytest.mark.parametrize("status", [
    "SUCCEEDED", "FAILED", "TIMED_OUT", "CANCELLED",
])
def test_terminal_status_requires_finish_time(execution_input, status):
    with pytest.raises(
        ValidationError,
        match="Terminal status requires finished_at",
    ):
        ExecutionRecord(
            request=execution_input,
            status=status,
            created_at=datetime.now(timezone.utc),
        )


def test_running_requires_start_time(execution_input):
    with pytest.raises(
        ValidationError,
        match="RUNNING requires started_at",
    ):
        ExecutionRecord(
            request=execution_input,
            status="RUNNING",
            created_at=datetime.now(timezone.utc),
        )


def test_running_cannot_have_finish_time(execution_input):
    now = datetime.now(timezone.utc)

    with pytest.raises(
        ValidationError,
        match="Active execution cannot have finished_at",
    ):
        ExecutionRecord(
            request=execution_input,
            status="RUNNING",
            created_at=now,
            started_at=now,
            finished_at=now,
        )


def test_finish_cannot_precede_start(execution_input):
    now = datetime.now(timezone.utc)

    with pytest.raises(
        ValidationError,
        match="finished_at precedes execution",
    ):
        ExecutionRecord(
            request=execution_input,
            status="FAILED",
            created_at=now,
            started_at=now + timedelta(seconds=2),
            finished_at=now + timedelta(seconds=1),
        )


def test_failed_start_can_have_no_metrics(execution_input):
    now = datetime.now(timezone.utc)

    record = ExecutionRecord(
        request=execution_input,
        status="FAILED",
        created_at=now,
        finished_at=now + timedelta(seconds=1),
        reason="Could not start the load-generator container.",
        result=RawExecutionResults(exit_code=None),
    )

    assert record.started_at is None
    assert record.result.artifacts.summary is None
    assert ExecutionRecord.model_validate_json(
        record.model_dump_json()
    ) == record

def test_remote_artifacts_are_optional_and_round_trip(execution_input):
    """Local runs have none; Kubernetes runs carry the gs:// copies next to the local paths."""
    now = datetime.now(timezone.utc)
    assert RawExecutionResults(exit_code=0).remote_artifacts is None
    # A result stored before the field existed still validates.
    assert RawExecutionResults.model_validate({"exit_code": 0, "artifacts": {}}).remote_artifacts is None

    prefix = "gs://atlas-artifacts/campaigns/campaign-1/runs/run-1/0123abcd"
    record = ExecutionRecord(
        request=execution_input,
        status="SUCCEEDED",
        created_at=now,
        started_at=now,
        finished_at=now + timedelta(seconds=15),
        result=RawExecutionResults(
            exit_code=0,
            artifacts={"raw_metrics": "/atlas-runtime/executor/runs/abc/metrics.json.gz"},
            remote_artifacts={"raw_metrics": f"{prefix}/metrics.json.gz", "summary": f"{prefix}/summary.json"},
        ),
    )
    dumped = record.model_dump(mode="json")["result"]
    assert dumped["remote_artifacts"]["raw_metrics"] == f"{prefix}/metrics.json.gz"
    assert dumped["remote_artifacts"]["stdout"] is None
    assert ExecutionRecord.model_validate_json(record.model_dump_json()) == record

    with pytest.raises(ValidationError):  # the contract still rejects fields it does not know
        RawExecutionResults.model_validate({"remote_artifacts": {"exit_code": "gs://x/exit_code"}})
