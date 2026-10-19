"""Small helpers shared across the service."""

import copy
import uuid
from datetime import datetime, timezone
from typing import Any


def new_id() -> str:
    return str(uuid.uuid4())


def short_id(value: str, length: int = 8) -> str:
    """Kubernetes-friendly short form of a UUID, used for names such as svc-<deployment8>."""
    return value.replace("-", "")[:length]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def deep_merge(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    """Return a copy of base with override merged in; values in override win (user settings take precedence)."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def dig(data: dict[str, Any] | None, path: str, default: Any = None) -> Any:
    """Read a dotted path from nested dicts, e.g. dig(spec, "constraints.budgets.max_experiments")."""
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current
