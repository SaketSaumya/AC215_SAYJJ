"""User-flow rules shared by the Request Validator, the k6 renderer and the coordinator's API views.

A flow's steps may use `{{name}}` for an input or for a value an earlier step saved with `extract`. Secret inputs
never appear in API responses, reports or model prompts (mask_spec), and reach k6 only through an environment
variable (secret_inputs)."""

import re
from typing import Any

from .campaign import UserFlow

VARIABLE = re.compile(r"\{\{\s*(\$?[A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
# Set by the load generator for every journey: $id (an integer unique to the journey within the run), $uuid,
# $user (1..users) and $journey (1..journeys per user). Inputs and saved values cannot start with "$".
BUILT_IN = frozenset({"$id", "$uuid", "$user", "$journey"})
MASK = "••••••"


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def used_variables(step) -> set[str]:
    texts = [step.path, *step.headers.values(), *_strings(step.body), *_strings([c.value for c in step.expect.checks])]
    return {m.group(1) for text in texts for m in VARIABLE.finditer(text)}


def flow_problems(flow: UserFlow) -> list[tuple[str, str]]:
    """(field, message) for every structural problem: a variable used before it exists, a name defined twice,
    a path that is not relative."""
    out: list[tuple[str, str]] = []
    known: set[str] = set(BUILT_IN)
    for i, item in enumerate(flow.inputs):
        if item.name in known:
            out.append((f"flow.inputs[{i}].name", f"input {item.name!r} is defined twice"))
        known.add(item.name)
    for i, step in enumerate(flow.steps):
        field = f"flow.steps[{i}]"
        if not step.path.startswith("/") or step.path.startswith("//") or "\\" in step.path:
            out.append((f"{field}.path", "the path must start with a single '/' (the flow runs against the target)"))
        for name in sorted(used_variables(step) - known):
            if name.startswith("$"):
                reason = f"which is not a built-in variable ({', '.join(sorted(BUILT_IN))})"
            else:
                reason = "before any input or earlier step defines it"
            out.append((field, f"step {i + 1} ({step.name}) uses {{{{{name}}}}} {reason}"))
        for name in step.extract:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,39}", name):
                out.append((f"{field}.extract", f"{name!r} is not a valid variable name"))
        known |= set(step.extract)
    return out


def secret_inputs(flow: UserFlow | None) -> dict[str, str]:
    return {i.name: i.value for i in flow.inputs if i.secret} if flow else {}


def mask_spec(spec: dict[str, Any] | None) -> dict[str, Any] | None:
    """A copy of a CampaignSpec dict with secret flow input values replaced by a mask."""
    if not isinstance(spec, dict) or not isinstance(spec.get("flow"), dict):
        return spec
    flow = dict(spec["flow"])
    flow["inputs"] = [{**i, "value": MASK} if isinstance(i, dict) and i.get("secret") else i
                      for i in flow.get("inputs") or []]
    return {**spec, "flow": flow}


def mask_secrets(value: Any) -> Any:
    """mask_spec applied wherever a spec-shaped dict (one with a "flow") appears: specs, drafts, messages."""
    if isinstance(value, list):
        return [mask_secrets(item) for item in value]
    if not isinstance(value, dict):
        return value
    out = {key: mask_secrets(item) for key, item in value.items()}
    return mask_spec(out) if isinstance(out.get("flow"), dict) else out


# The same shapes the k6 flow script masks in response samples (see executor/k6/flow_script.py).
_TOKEN_LIKE = re.compile(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*|\b(?:Bearer|Basic)\s+[\w.~+/=-]{12,}")
_SENSITIVE_PAIR = re.compile(r"((?:token|secret|pass(?:word)?|api_?key|auth|session|cookie|credential)[A-Za-z_]*"
                             r"[\"']?\s*[:=]\s*[\"']?)([^\s\"'&,;}<]+)", re.IGNORECASE)


def redact_sample(text: str) -> str:
    """A second pass over a response sample before it reaches a model prompt: values shaped like tokens and values
    of sensitive keys. The k6 script has already masked secret inputs, which only it knows."""
    return _SENSITIVE_PAIR.sub(lambda m: m.group(1) + "••••", _TOKEN_LIKE.sub("••••", text))
