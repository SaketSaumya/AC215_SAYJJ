"""Checks on the target a k6 run is aimed at, shared by the Docker and Kubernetes runtimes."""

from atlas_contracts.endpoints import endpoint_origin
from atlas_contracts.execution import ExecutionInput


def check_endpoint_run(request: ExecutionInput) -> None:
    """A running-endpoint run must use the harness's own registration of exactly the approved endpoint."""
    deployment, target = request.deployment, request.campaign_spec.target
    if deployment.backend != "external" or not target.url:
        raise ValueError("An endpoint target runs only against its registered endpoint")
    if endpoint_origin(deployment.service_endpoint or "") != endpoint_origin(target.url):
        raise ValueError("Deployment endpoint differs from the approved endpoint")
