"""Approved targets. When a user approves a campaign, each container image in the approved request becomes one of
that user's approved targets, so New Test can offer it again. Shared targets (owner_id null, such as the seeded
QuickPizza) are never duplicated. Only registry images are recorded: uploads point at the user's own files, and
endpoint targets come from the administrator's allowlist instead. Environment variables are left out because they
may hold secrets."""

import hashlib
from typing import Any


def image_ref(image: str) -> str:
    """Normalize an image reference so the same image matches however it was typed: no tag means `latest`."""
    image = image.strip()
    if "@" in image:
        return image
    last = image.rsplit("/", 1)[-1]
    return image if ":" in last else f"{image}:latest"


def image_name(image: str) -> str:
    """`ghcr.io/grafana/quickpizza-local:latest` -> `quickpizza-local`."""
    return image.split("@", 1)[0].rsplit("/", 1)[-1].split(":", 1)[0] or image


def approved_target(owner_id: str, target: dict[str, Any] | None) -> dict[str, Any] | None:
    """The `targets` row for one approved spec's target, or None when the target is not a registry image."""
    if not target or target.get("type") != "docker_image" or target.get("upload") or not target.get("image"):
        return None
    image = image_ref(target["image"])
    digest = hashlib.sha256(f"{owner_id}\n{image}".encode()).hexdigest()[:16]
    return {
        "id": f"t-{digest}",
        "owner_id": owner_id,
        "name": image_name(image),
        "target": {
            "type": "docker_image",
            "image": image,
            "port": target.get("port"),
            "health_path": target.get("health_path"),
        },
    }
