"""Pure Compose rendering/checks. No Docker or model access in this module."""
import hashlib
import json
import re

import yaml
from yaml.tokens import AliasToken, AnchorToken

from .campaign import TargetType, UploadKind
from .provisioning import ProvisioningContext

NETWORK = "atlas-local"
MAX_YAML_BYTES = 65536


def names_for_ids(campaign_id: str, deployment_id: str) -> tuple[str, str]:
    identity = json.dumps([campaign_id, deployment_id]).encode()
    suffix = hashlib.sha256(identity).hexdigest()[:24]
    return f"atlas-{suffix}", f"target-{suffix}"


def deployment_names(context: ProvisioningContext) -> tuple[str, str]:
    return names_for_ids(context.campaign_id, context.deployment_id)


def image_for_context(context: ProvisioningContext) -> str:
    if context.campaign.target.upload is not None:
        return f"atlas-upload/{deployment_names(context)[0]}:local"
    if context.campaign.target.git is not None:
        return f"atlas-git/{deployment_names(context)[0]}:local"
    return context.campaign.target.image or ""


def builds_locally(context: ProvisioningContext) -> bool:
    """The image is loaded from an upload or built from a repository on this host, never pulled."""
    target = context.campaign.target
    return target.upload is not None or target.git is not None


def bundle_hash(compose_yaml: str) -> str:
    return hashlib.sha256(compose_yaml.encode()).hexdigest()


def validate_context(context: ProvisioningContext) -> None:
    target = context.campaign.target
    if target.type != TargetType.DOCKER_IMAGE:
        raise ValueError("Provisioning requires a docker_image target; existing endpoints bypass it")
    # Avoid Compose interpolation and control characters; registry validity is Docker's check.
    if sum(x is not None for x in (target.image, target.upload, target.git)) > 1:
        raise ValueError("Give one image source: an image reference, an upload or a Git repository")
    if target.git is not None:
        pass  # the URL and ref patterns are enforced by the GitSource contract
    elif target.upload is not None:
        if target.upload.kind != UploadKind.IMAGE_TAR:
            raise ValueError(
                "Provisioning supports docker-save image tar uploads; Dockerfile zip builds are not supported")
    elif not target.image or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:@-]{0,511}", target.image):
        raise ValueError("A nonempty Docker image reference without interpolation is required")
    if target.port is None:
        raise ValueError("target.port must be resolved before provisioning")
    if target.env:
        raise ValueError("Environment variables are not supported for V1")
    if target.health_path is not None:
        if not re.fullmatch(r"/(?!/)[^\s\x00-\x1f#]*", target.health_path):
            raise ValueError("health_path must be a relative HTTP path beginning with one slash")


def compose_document(context: ProvisioningContext) -> dict:
    if context.backend != "compose":
        raise ValueError("Compose worker requires the compose backend")
    validate_context(context)
    project, service = deployment_names(context)
    return {
        "name": project,
        "services": {
            service: {
                "image": image_for_context(context),
                "cpus": str(context.service.cpu),
                "mem_limit": f"{context.service.memory_mb}m",
                "restart": "no",
                "labels": {"atlas.managed": "true", "atlas.deployment": project},
                "ports": [{"target": context.campaign.target.port, "published": "0",
                           "host_ip": "127.0.0.1", "protocol": "tcp"}],
                "networks": {"atlas": {"aliases": [service]}},
            }
        },
        "networks": {"atlas": {"external": True, "name": NETWORK}},
    }


class _UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in mapping:
            raise ValueError("Compose mapping keys must be unique strings")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def check_manifests(context: ProvisioningContext, compose_yaml: str) -> dict:
    """An exact V1 allowlist, including all names, network settings and resource limits."""
    expected = compose_document(context)
    if len(compose_yaml.encode()) > MAX_YAML_BYTES:
        raise ValueError("Compose YAML exceeds 64 KiB")
    try:
        if any(isinstance(t, (AliasToken, AnchorToken)) for t in yaml.scan(compose_yaml)):
            raise ValueError("YAML anchors and aliases are not supported")
        actual = yaml.load(compose_yaml, Loader=_UniqueLoader)
        # JSON comparison distinguishes bool/int values and rejects non-JSON YAML types.
        if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
            raise ValueError("Compose document does not match the approved V1 configuration")
    except (yaml.YAMLError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid Compose YAML") from exc
    return actual
