"""Pure, exact allowlist for isolated Kubernetes targets. No cluster credentials."""
import json

import yaml
from yaml.tokens import AliasToken, AnchorToken

from .compose import MAX_YAML_BYTES, _UniqueLoader, deployment_names, validate_context as validate_common
from .provisioning import ProvisioningContext


def validate_context(context: ProvisioningContext) -> None:
    validate_common(context)
    if context.backend != "kubernetes":
        raise ValueError("Kubernetes provisioning requires the kubernetes backend")
    if abs(context.service.cpu * 1000 - round(context.service.cpu * 1000)) > 1e-8:
        raise ValueError("Kubernetes CPU must use whole millicores")
    if context.campaign.target.upload is not None:
        raise ValueError(
            "Kubernetes targets require a registry image. Publish the uploaded image to Artifact Registry first.")
    if context.campaign.target.git is not None:
        raise ValueError("Kubernetes targets require a registry image. "
                         "Build the repository and push it to Artifact Registry first.")


def labels(context: ProvisioningContext) -> dict:
    return {"atlas.managed": "true", "atlas.deployment": deployment_names(context)[0]}


def kubernetes_document(context: ProvisioningContext) -> dict:
    validate_context(context)
    _, name = deployment_names(context)
    target = context.campaign.target
    metadata = {"name": name, "namespace": context.namespace, "labels": labels(context)}
    resources = {"cpu": f"{round(context.service.cpu * 1000)}m", "memory": f"{context.service.memory_mb}Mi"}
    probe = ({"httpGet": {"path": target.health_path, "port": target.port}} if target.health_path
             else {"tcpSocket": {"port": target.port}})
    container = {
        "name": "target", "image": target.image, "imagePullPolicy": "Always",
        "ports": [{"name": "http", "containerPort": target.port, "protocol": "TCP"}],
        "resources": {"requests": resources, "limits": dict(resources)},
        "readinessProbe": {**probe, "periodSeconds": 3, "timeoutSeconds": 2, "failureThreshold": 3},
        "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
    }
    deployment = {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata, "spec": {
        "replicas": 1, "selector": {"matchLabels": labels(context)},
        "strategy": {"type": "Recreate"}, "progressDeadlineSeconds": 240,
        "template": {"metadata": {"labels": labels(context)}, "spec": {
            "automountServiceAccountToken": False, "containers": [container],
            "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
        }},
    }}
    service = {"apiVersion": "v1", "kind": "Service", "metadata": {**metadata, "labels": labels(context)}, "spec": {
        "type": "ClusterIP", "selector": labels(context),
        "ports": [{"name": "http", "port": target.port, "targetPort": target.port, "protocol": "TCP"}],
    }}
    return {"apiVersion": "v1", "kind": "List", "items": [deployment, service]}


def check_manifests(context: ProvisioningContext, manifest: str) -> dict:
    expected = kubernetes_document(context)
    if len(manifest.encode()) > MAX_YAML_BYTES:
        raise ValueError("Kubernetes YAML exceeds 64 KiB")
    try:
        if any(isinstance(t, (AliasToken, AnchorToken)) for t in yaml.scan(manifest)):
            raise ValueError("YAML anchors and aliases are not supported")
        actual = yaml.load(manifest, Loader=_UniqueLoader)
        if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
            raise ValueError("Kubernetes manifests do not match the approved target configuration")
    except (yaml.YAMLError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid Kubernetes YAML") from exc
    return actual
