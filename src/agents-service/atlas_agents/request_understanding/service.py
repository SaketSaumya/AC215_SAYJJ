"""Request Understanding: turns a user's intent into one or more CampaignSpecs.

The LLM only extracts what the user said (agent.py). This module does the rest in
plain code: merging, required fields, follow-up questions, rounds and defaults.
It is stateless: the draft comes in with the request and goes back in the result.

State is handled as flat leaves keyed by path, e.g. "target.port",
"specs[1].slo.p99_latency_ms", "total_budget_usd", the same paths as field_sources.
"""

import json
import math
import re
from typing import Any, get_args

from pydantic import BaseModel, ValidationError

from atlas_contracts.campaign import CampaignSpec, Target
from atlas_contracts.request import (
    COST_PER_SECOND_USD,
    MAX_CLARIFICATION_ROUNDS,
    CampaignRequest,
    FieldSource,
    RequestDraft,
    RequestUnderstandingResult,
    UnderstandingStatus,
)

from .agent import LLM, GeminiLLM, build_extract_prompt

# ---------- defaults ----------

DEFAULT_TOTAL_BUDGET_USD = 5.0
DEFAULT_MAX_EXPERIMENTS = 10
MIN_EXPERIMENTS = 1
MIN_DEFAULT_MAX_RPS = 1_000
DEFAULTS = {  # per campaign
    "slo.max_error_rate": 0.01,
    "constraints.budget.max_total_runtime_sec": 3_600,
    "constraints.execution.max_concurrency": 100,
    "constraints.execution.max_experiment_duration_sec": 300,
}

# ---------- follow-up questions ----------

QUESTIONS = {
    "target.type": "What should we test: a Docker image, a Git repository to build, or our sample service URL?",
    "target.url": "What is the URL of the service?",
    "target.image": "Which Docker image should we test (e.g. myuser/shop:1.0)?",
    "target.upload": (
        "Please upload your service as an image tar (from `docker save`), tell us the image name "
        "(e.g. myuser/shop:1.0), or give a Git repository with a Dockerfile at its top level."
    ),
    "target.git": "Which Git repository should we build (an https link, e.g. https://github.com/org/app)?",
    "target.port": "Which port does the container listen on?",
    "objective.type": (
        "What do you want to learn: performance at a fixed load, the maximum load "
        "that meets your SLO, or where the bottleneck is?"
    ),
    "workload": "Which request should we send (e.g. GET /api/items)?",
    "slo": "What counts as acceptable (e.g. p99 latency under 200 ms, or error rate under 1%)?",
    "workload.target_rps": "How many requests per second should we send?",
}
QUESTION_KEY = {  # asked together
    "workload.method": "workload",
    "workload.path": "workload",
    "slo.p95_latency_ms": "slo",
    "slo.p99_latency_ms": "slo",
    "slo.max_error_rate": "slo",
}
INVALID_PREFIX = "That value didn't look right."
# Plain names for fields without a question of their own, used when their value is not valid.
FIELD_NAMES = {
    "total_budget_usd": "the total budget in USD",
    "target.health_path": "the health check path",
    "target.env": "the environment variables",
    "workload.headers": "the request headers",
    "workload.body": "the request body",
    "constraints.budget.max_cost_usd": "this campaign's budget in USD",
    "constraints.budget.max_experiments": "the number of experiments",
    "constraints.budget.max_total_runtime_sec": "the total run time in seconds",
    "constraints.execution.max_rps": "the maximum requests per second",
    "constraints.execution.max_concurrency": "the maximum number of concurrent requests",
    "constraints.execution.max_experiment_duration_sec": "the length of one experiment in seconds",
}

UNSUPPORTED_ROUNDS = "please resubmit a complete request"


# ---------- agent ----------


class RequestUnderstandingAgent:
    def __init__(self, llm: LLM | None = None) -> None:
        self.llm = llm or GeminiLLM()

    async def understand(self, request: CampaignRequest) -> RequestUnderstandingResult:
        draft = request.draft or RequestDraft(session_id=request.session_id)
        old, old_count = _draft_leaves(draft)

        # This round's text, read by the LLM as the complete updated state, then this round's JSON on top.
        choice = (request.spec or {}).get("conflict_resolution")
        answer = (request.intent or "").strip().lower().rstrip(".! ")
        if draft.conflicts and answer in ("use form values", "use description values"):
            choice = "form" if answer == "use form values" else "description"
        if draft.conflicts and choice in ("form", "description"):
            leaves, count = dict(old), old_count
        elif request.intent and request.intent.strip():
            leaves, count = _leaves_of(await self.llm.extract(build_extract_prompt(draft, request.intent)))
            # The model never sees or sets a user flow; keep the draft's (see build_extract_prompt).
            leaves = {p: v for p, v in leaves.items() if not p.endswith(".flow")}
            leaves.update({p: v for p, v in old.items() if p.endswith(".flow")})
        else:
            leaves, count = dict(old), old_count
        if request.spec:
            spec_leaves, spec_count = _leaves_of(request.spec)
            if "shared_settings" in request.spec:
                spec_leaves = {p: v for p, v in spec_leaves.items() if p.startswith("specs[")}
            leaves.update(spec_leaves)
            count = max(count, spec_count)
        _apply_git(leaves)
        _apply_upload(leaves, request, old)
        shared, form, conflicts = _shared_form(request, draft, leaves, max(count, 1), choice)
        count = max(count, 1) if form else count
        if conflicts:
            round_ = draft.round + 1
            if round_ > MAX_CLARIFICATION_ROUNDS:
                return _unsupported(request, UNSUPPORTED_ROUNDS)
            questions = []
            for field, alternatives in conflicts.items():
                if field.endswith(("headers", "body")):
                    text = "the form and description contain different values"
                else:
                    text = (
                        f"form says {json.dumps(alternatives['form'])}; "
                        f"description says {json.dumps(alternatives['description'])}"
                    )
                questions.append(f"Conflict in {field}: {text}.")
            questions.append(
                "Reply 'Use form values' or 'Use description values' to resolve these conflicts. "
                "Only conflicting fields change; other form settings apply to every campaign."
            )
            target, specs, total = _unflatten(leaves, count)
            pending = RequestDraft(
                session_id=request.session_id,
                target=target,
                specs=specs,
                total_budget_usd=total,
                shared_settings=shared,
                form_values=form,
                conflicts=conflicts,
                field_sources={p: FieldSource.USER for p in leaves},
                questions=questions,
                missing_fields=list(conflicts),
                round=round_,
            )
            return RequestUnderstandingResult(
                request_id=request.request_id,
                status=UnderstandingStatus.INCOMPLETE,
                missing_fields=list(conflicts),
                clarification_questions=questions,
                draft=pending,
            )

        # Unchanged values keep their old source; new or changed ones come from the user.
        # Known gap: a user who restates an old default (e.g. "max RPS 1000") keeps it marked default.
        sources = {
            path: (
                draft.field_sources.get(path, FieldSource.USER)
                if path in old and old[path] == value
                else FieldSource.USER
            )
            for path, value in leaves.items()
        }
        # Defaults are recomputed every round, e.g. the budget split changes when a campaign is added.
        for path in [p for p, s in sources.items() if s is FieldSource.DEFAULT]:
            del leaves[path], sources[path]

        missing = _missing(leaves, max(count, 1))
        invalid: list[str] = []
        if not missing:
            specs, total, invalid = _resolve(leaves, sources, count, split_remainder=bool(form))
            if not invalid:
                return RequestUnderstandingResult(
                    request_id=request.request_id,
                    status=UnderstandingStatus.RESOLVED,
                    specs=specs,
                    total_budget_usd=total,
                    field_sources=sources,
                    draft=RequestDraft(session_id=request.session_id, shared_settings=shared, form_values=form),
                )
            # Drop the bad values so the next round does not copy them, and ask again.
            for path in invalid:
                leaves.pop(path, None)
                sources.pop(path, None)
            missing = invalid

        # Defaults never go into the draft; they are recomputed once everything is known.
        for path in [p for p, s in sources.items() if s is FieldSource.DEFAULT]:
            del leaves[path], sources[path]

        round_ = draft.round + 1
        if round_ > MAX_CLARIFICATION_ROUNDS:
            return _unsupported(request, UNSUPPORTED_ROUNDS)
        questions = _questions(missing, max(count, 1), invalid)
        target, specs, total = _unflatten(leaves, count)
        new_draft = RequestDraft(
            session_id=request.session_id,
            target=target,
            specs=specs,
            total_budget_usd=total,
            field_sources=sources,
            missing_fields=list(missing),
            questions=questions,
            round=round_,
            shared_settings=shared,
            form_values=form,
        )
        return RequestUnderstandingResult(
            request_id=request.request_id,
            status=UnderstandingStatus.INCOMPLETE,
            missing_fields=list(missing),
            clarification_questions=questions,
            draft=new_draft,
        )


def _apply_git(leaves: dict[str, Any]) -> None:
    """A source repository is built into a docker_image target (target.git). The model may still answer with
    type `git_repo` and the link in `url`, so that shape is converted rather than rejected."""
    if leaves.get("target.type") == "git_repo":
        leaves["target.type"] = "docker_image"
        if "target.url" in leaves and "target.git" not in leaves:
            leaves["target.git"] = {"url": leaves.pop("target.url")}
    elif "target.git" in leaves and leaves.get("target.type") in (None, "docker_image"):
        leaves["target.type"] = "docker_image"


def _apply_upload(leaves: dict[str, Any], request: CampaignRequest, old: dict[str, Any]) -> None:
    """target.upload only ever comes from request.upload, which the Coordinator sets after storing the
    user's file (or from the draft, for a file uploaded in an earlier round). Whatever the model or the
    user's own JSON put there is dropped, so no one can point the validator at an arbitrary path."""
    leaves.pop("target.upload", None)
    if request.upload:
        leaves.setdefault("target.type", "docker_image")  # a file was uploaded, so the target is an image
        upload = request.upload.model_dump(mode="json", exclude_none=True)
    else:
        upload = old.get("target.upload")
    if upload and leaves.get("target.type") == "docker_image":  # dropped if the user switched to a URL
        leaves["target.upload"] = upload


def _unsupported(request: CampaignRequest, reason: str) -> RequestUnderstandingResult:
    return RequestUnderstandingResult(
        request_id=request.request_id,
        status=UnderstandingStatus.UNSUPPORTED,
        reason=reason,
    )


# ---------- required fields and questions ----------


def _missing(leaves: dict[str, Any], count: int) -> list[str]:
    out = []
    target_type = leaves.get("target.type")
    if target_type is None:
        out.append("target.type")
    elif target_type == "endpoint":
        out += [p for p in ("target.url",) if p not in leaves]
    elif target_type == "docker_image":
        if not any(p in leaves for p in ("target.image", "target.upload", "target.git")):  # any one is enough
            out.append("target.upload")
        if "target.port" not in leaves:
            out.append("target.port")

    for i in range(count):
        p = f"specs[{i}]."
        out += [p + f for f in ("objective.type", "workload.method", "workload.path") if p + f not in leaves]
        objective = leaves.get(p + "objective.type")
        # Only user-given SLOs count here: the max_error_rate default is added later.
        if objective == "capacity_estimation" and not any(
            p + f in leaves for f in ("slo.p95_latency_ms", "slo.p99_latency_ms", "slo.max_error_rate")
        ):
            out.append(p + "slo")
        if objective == "performance_characterization" and p + "workload.target_rps" not in leaves:
            out.append(p + "workload.target_rps")
    return out


def _questions(missing: list[str], count: int, invalid: list[str]) -> list[str]:
    """One question per kind of gap, naming the campaigns unless it applies to all of them."""
    asked: dict[str, list[int]] = {}
    for path in missing:
        index, field = _split_spec_path(path)
        key = QUESTION_KEY.get(field, field)
        if path in invalid:
            key = f"invalid:{key}"
        asked.setdefault(key, [])
        if index is not None and index not in asked[key]:
            asked[key].append(index)

    out = []
    for key, indexes in asked.items():
        if key.startswith("invalid:"):
            # Never show internal field names: reuse the field's question, or name it in plain words.
            field = key[len("invalid:") :]
            name = FIELD_NAMES.get(field, field.rsplit(".", 1)[-1].replace("_", " "))
            text = f"{INVALID_PREFIX} {QUESTIONS.get(field, f'What should {name} be?')}"
        else:
            text = QUESTIONS[key]
        if indexes and len(indexes) < count:
            names = ", ".join(str(i + 1) for i in indexes)
            text = f"For campaign {names}: {text}"
        out.append(text)
    return out


# ---------- defaults and building the specs ----------


def _resolve(leaves: dict[str, Any], sources: dict[str, FieldSource], count: int, split_remainder: bool = False):
    """Fill defaults into leaves and sources, then build the specs.
    Returns (specs, total_budget_usd, invalid_paths)."""

    def default(path: str, value: Any) -> None:
        if path not in leaves:
            leaves[path] = value
            sources[path] = FieldSource.DEFAULT

    # The defaults below are computed from these, so they must be valid first; anything else is
    # asked again (and e.g. a bad target_rps never leaks into the max_rps default).
    positive_ints = [
        f"specs[{i}].{f}"
        for i in range(count)
        for f in ("workload.target_rps", "constraints.execution.max_experiment_duration_sec")
    ]
    non_negative = ["total_budget_usd"] + [f"specs[{i}].constraints.budget.max_cost_usd" for i in range(count)]
    invalid = [p for p in positive_ints if p in leaves and not (_is_whole(leaves[p]) and leaves[p] > 0)]
    invalid += [p for p in non_negative if p in leaves and not (_is_number(leaves[p]) and leaves[p] >= 0)]
    if invalid:
        return [], None, invalid

    # Without a total, the default must at least cover the campaign budgets the user gave.
    cost_paths = [f"specs[{i}].constraints.budget.max_cost_usd" for i in range(count)]
    given = sum(leaves[c] for c in cost_paths if c in leaves)
    default("total_budget_usd", max(DEFAULT_TOTAL_BUDGET_USD, given))
    total = leaves["total_budget_usd"]

    for i in range(count):
        p = f"specs[{i}]."
        for field, value in DEFAULTS.items():
            default(p + field, value)
        default(p + "constraints.execution.max_rps", max(MIN_DEFAULT_MAX_RPS, leaves.get(p + "workload.target_rps", 0)))

    # Split what is left of the total evenly over the campaigns without their own budget,
    # rounded down to the cent so the shares never add up to more than the total ($2 / 3 -> $0.66).
    open_paths = [c for c in cost_paths if c not in leaves]
    cents = math.floor(max(total - given, 0) * 100 + 1e-9)
    for i, c in enumerate(open_paths):
        if split_remainder:
            whole, remainder = divmod(cents, len(open_paths))
            default(c, (whole + (i < remainder)) / 100)
        else:
            share = max(total - given, 0) / len(open_paths)
            default(c, math.floor(share * 100 + 1e-9) / 100)

    for i in range(count):
        p = f"specs[{i}]."
        cost_per_experiment = leaves[p + "constraints.execution.max_experiment_duration_sec"] * COST_PER_SECOND_USD
        budget = leaves[p + "constraints.budget.max_cost_usd"]
        affordable = math.floor(budget / cost_per_experiment + 1e-9)  # tolerance for float division
        # Not even one experiment fits: keep the usual default and let the validator report it.
        default(
            p + "constraints.budget.max_experiments",
            min(DEFAULT_MAX_EXPERIMENTS, affordable) if affordable >= MIN_EXPERIMENTS else DEFAULT_MAX_EXPERIMENTS,
        )

    target, raw_specs, _ = _unflatten(leaves, count)
    specs, invalid = [], []
    for i, raw in enumerate(raw_specs):
        try:
            specs.append(CampaignSpec.model_validate({**raw, "target": target}))
        except ValidationError as e:
            for err in e.errors():
                loc = ".".join(str(part) for part in err["loc"])
                path = _stored_path(loc if loc.startswith("target") else f"specs[{i}].{loc}", leaves)
                if path not in invalid:
                    invalid.append(path)
    return specs, total, invalid


def _stored_path(path: str, leaves: dict[str, Any]) -> str:
    """The leaf an error belongs to. An error inside a dict field such as workload.headers is
    reported deeper (workload.headers.X-Retry), but the value is stored, and dropped, as a whole."""
    candidate = path
    while candidate not in leaves and "." in candidate:
        candidate = candidate.rsplit(".", 1)[0]
    return candidate if candidate in leaves else path


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_whole(value: Any) -> bool:
    return _is_number(value) and float(value).is_integer()


# ---------- flat leaves <-> nested state ----------


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    """Field name -> nested schema for sub-models, or None for a leaf (dicts and bodies are leaves)."""
    out = {}
    for name, field in model.model_fields.items():
        ann = field.annotation
        out[name] = _schema(ann) if isinstance(ann, type) and issubclass(ann, BaseModel) else None
    return out


def _numeric_fields(model: type[BaseModel], prefix: str = "") -> set[str]:
    """Dotted paths of the int and float fields, e.g. "target.port", "slo.p99_latency_ms"."""
    out = set()
    for name, field in model.model_fields.items():
        ann = field.annotation
        if isinstance(ann, type) and issubclass(ann, BaseModel):
            out |= _numeric_fields(ann, f"{prefix}{name}.")
        elif {int, float} & set(get_args(ann) or (ann,)):
            out.add(prefix + name)
    return out


TARGET_SCHEMA = _schema(Target)
SPEC_SCHEMA = {k: v for k, v in _schema(CampaignSpec).items() if k != "target"}
NUMERIC_FIELDS = _numeric_fields(CampaignSpec) | {"total_budget_usd"}
_SPEC_PATH = re.compile(r"^specs\[(\d+)\]\.(.+)$")
_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)$")


def _flatten(data: Any, schema: dict[str, Any], prefix: str, out: dict[str, Any]) -> None:
    """Keep only known fields with a value; null and blank strings count as not given."""
    if not isinstance(data, dict):
        return
    for key, value in data.items():
        if key not in schema or value is None or (isinstance(value, str) and not value.strip()):
            continue
        if schema[key] is None:
            out[prefix + key] = value
        else:
            _flatten(value, schema[key], f"{prefix}{key}.", out)


def _leaves_of(state: Any) -> tuple[dict[str, Any], int]:
    """Leaves and campaign count of a state shaped like the draft (LLM output or request.spec)."""
    out: dict[str, Any] = {}
    if not isinstance(state, dict):
        return out, 0
    _flatten(state.get("target"), TARGET_SCHEMA, "target.", out)
    specs = [s for s in state.get("specs") or [] if isinstance(s, dict)] if isinstance(state.get("specs"), list) else []
    for i, spec in enumerate(specs):
        _flatten(spec, SPEC_SCHEMA, f"specs[{i}].", out)
    if state.get("total_budget_usd") is not None:
        out["total_budget_usd"] = state["total_budget_usd"]
    _normalize(out)
    return out, len(specs)


def _normalize(leaves: dict[str, Any]) -> None:
    """Fix small format slips so the user is not asked again for something they said right:
    "get" -> "GET", "100" -> 100 in number fields, "api" -> "/api"."""
    for path, value in leaves.items():
        if not isinstance(value, str):
            continue
        field = _split_spec_path(path)[1]
        if field == "workload.method":
            leaves[path] = value.strip().upper()
        elif field == "workload.path":
            leaves[path] = value.strip() if value.strip().startswith("/") else "/" + value.strip()
        elif field in NUMERIC_FIELDS:
            text = value.strip().replace(",", "").replace("_", "")  # "10,000" -> 10000
            if _NUMBER.match(text):
                leaves[path] = int(text) if text.lstrip("+-").isdigit() else float(text)


def _draft_leaves(draft: RequestDraft) -> tuple[dict[str, Any], int]:
    return _leaves_of({"target": draft.target, "specs": draft.specs, "total_budget_usd": draft.total_budget_usd})


def _unflatten(leaves: dict[str, Any], count: int) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    target: dict[str, Any] = {}
    specs: list[dict[str, Any]] = [{} for _ in range(count)]
    for path, value in leaves.items():
        index, field = _split_spec_path(path)
        if index is not None:
            if index < count:
                _set(specs[index], field, value)
        elif path.startswith("target."):
            _set(target, path[len("target.") :], value)
    return target, specs, leaves.get("total_budget_usd")


def _split_spec_path(path: str) -> tuple[int | None, str]:
    m = _SPEC_PATH.match(path)
    return (int(m.group(1)), m.group(2)) if m else (None, path)


def _set(data: dict[str, Any], dotted: str, value: Any) -> None:
    *parents, last = dotted.split(".")
    for key in parents:
        data = data.setdefault(key, {})
    data[last] = value


def _shared_form(request, draft, leaves, count, choice):
    """Broadcast trusted form settings after extracting text, but never silently hide a conflict.

    Legacy `specs` remains a per-campaign patch. New UI sends `shared_settings` and
    a request-wide budget. The model cannot create or change the trusted form map.
    """
    payload = request.spec or {}
    shared = dict(draft.shared_settings)
    form = dict(draft.form_values)
    if "shared_settings" in payload:
        shared = payload["shared_settings"] or {}
        flat = {}
        _flatten(shared, SPEC_SCHEMA, "", flat)
        # Cost is request-wide in this mode, not a setting copied into each budget.
        flat.pop("constraints.budget.max_cost_usd", None)
        form.update({"shared." + k: v for k, v in flat.items()})
        _flatten(payload.get("target"), TARGET_SCHEMA, "target.", form)
        form.pop("target.upload", None)
        if payload.get("total_budget_usd") is not None:
            form["total_budget_usd"] = payload["total_budget_usd"]
    if not form:
        return shared, form, {}

    # Normalise shared fields with the same rules as extracted spec leaves.
    normalized = {("specs[0]." + k[7:] if k.startswith("shared.") else k): v for k, v in form.items()}
    _normalize(normalized)
    form = {("shared." + k[len("specs[0].") :] if k.startswith("specs[0].") else k): v for k, v in normalized.items()}
    overrides, origins = {}, {}
    for key, value in form.items():
        paths = [f"specs[{i}].{key[7:]}" for i in range(count)] if key.startswith("shared.") else [key]
        for path in paths:
            overrides[path], origins[path] = value, key
    conflicts = dict(draft.conflicts)
    for path, value in overrides.items():
        if path in leaves and leaves[path] != value:
            conflicts[path] = {"form": value, "description": leaves[path]}
    if conflicts and choice not in ("form", "description"):
        return shared, form, conflicts
    if choice == "description":
        # Remove only conflicting shared constraints. Preserve the per-campaign
        # extracted alternatives (e.g. distinct rates) in the saved draft.
        removed = {origins[p] for p in conflicts if p in origins}
        form = {k: v for k, v in form.items() if k not in removed}
        overrides = {p: v for p, v in overrides.items() if origins[p] not in removed}
        for path, alternatives in conflicts.items():
            leaves[path] = alternatives["description"]
    shared = {}
    for key, value in form.items():
        if key.startswith("shared."):
            _set(shared, key[7:], value)
    leaves.update(overrides)
    if "total_budget_usd" in form or ("shared_settings" in payload and "total_budget_usd" in leaves):
        # Split total equally in _resolve; model-generated per-campaign budgets
        # must not reserve all funds for the first campaign.
        for i in range(count):
            leaves.pop(f"specs[{i}].constraints.budget.max_cost_usd", None)
    return shared, form, {}
