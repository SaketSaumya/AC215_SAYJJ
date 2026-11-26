"""Flow Drafting: a description of the journey and the service's API document in, a UserFlow draft out.

One model call drafts the flow. The reply is checked in code: it must be a valid UserFlow, follow the shared flow
rules (atlas_contracts.flow) and call only operations the document lists. If it does not, the problems are sent back
once for a corrected reply. A repair request also carries the flow that was tried and how its failing step failed.

Input values are never in the prompt: the request has input names only. The user reviews the draft in the
step-by-step form, and it runs only after the usual validation and approval.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from atlas_contracts.campaign import FlowRun, UserFlow
from atlas_contracts.flow import flow_problems, redact_sample
from atlas_contracts.flow_draft import FlowDraftRequest, FlowDraftResult, FlowDraftStatus

from atlas_agents.flow_drafting.document import ApiDocument, compact_document, documented
from atlas_agents.request_understanding.agent import LLM, InvalidLLMOutput

log = logging.getLogger(__name__)

PROMPT = (Path(__file__).parent / "prompts" / "draft.md").read_text()
_TAGS = re.compile(r"</?\s*(user_description|api_document|trial_result)\s*>", re.IGNORECASE)
_SECRET_NAME = re.compile(r"pass|secret|token|api_?key|credential", re.IGNORECASE)
MAX_NOTES = 5


def _untag(text: str) -> str:
    """User text sits between tags, so it must not be able to open or close them (repeat: removing one tag can
    join the pieces of another)."""
    while True:
        cleaned = _TAGS.sub("", text)
        if cleaned == text:
            return cleaned
        text = cleaned


def build_prompt(request: FlowDraftRequest, doc: ApiDocument) -> str:
    inputs = [{"name": i.name, "secret": i.secret} for i in request.inputs]
    if request.failure and request.current_flow:
        flow = request.current_flow.model_dump(mode="json", exclude={"run"})
        flow["inputs"] = [{"name": i["name"], "secret": i["secret"]} for i in flow["inputs"]]
        failure = request.failure
        step = request.current_flow.steps[failure.step_index]
        task = ("Repair a user flow. The flow below was run once against the service and failed at step "
                f"{failure.step_index + 1} ({step.name}). Change what is needed so the journey works, following "
                "the API document; keep the steps that worked unless the fix needs them changed. Return the "
                "whole corrected flow, and say in `notes` what you changed and why.")
        repair = (
            "## The flow that was tried\n\n```\n" + json.dumps(flow, indent=1) + "\n```\n\n"
            "## How it failed (the trial run's result; the response sample has secrets masked)\n\n<trial_result>\n"
            + _untag(redact_sample(f"Step {failure.step_index + 1} ({step.name}): {failure.reason}\n"
                                   f"Response sample: {failure.sample or '(none)'}")) + "\n</trial_result>\n"
        )
    else:
        task = ("Write a user flow for the journey the user describes, using the service's API document.")
        repair = ""
    values = {
        "task": task,
        "inputs": json.dumps(inputs) if inputs else "None yet: add the inputs the journey needs.",
        "repair": repair,
        "description": _untag(request.description),
        "document_kind": "OpenAPI, condensed" if doc.kind == "openapi" else "as the user uploaded it",
        "document": _untag(doc.text) + ("\n(cut: the document is longer than this)" if doc.truncated else ""),
    }
    # One pass, so a placeholder inside a filled-in value is never expanded.
    placeholder = r"\{\{(task|inputs|repair|description|document_kind|document)\}\}"
    return re.sub(placeholder, lambda m: values[m.group(1)], PROMPT)


class FlowDraftingAgent:
    def __init__(self, llm: LLM | None) -> None:
        self.llm = llm  # None: no model configured, so drafting is unavailable

    async def draft(self, request: FlowDraftRequest) -> FlowDraftResult:
        if self.llm is None:
            return _failed("ATLAS needs its AI model (Gemini) to draft a flow, and none is configured. "
                           "Write the steps by hand instead.")
        try:
            doc = compact_document(request.api_document)
        except Exception as exc:  # a document shaped in a way compaction does not expect: report it, never crash
            log.warning("flow drafting: could not read the API document: %s", exc)
            return _failed("ATLAS could not read the API document. Check that it is valid OpenAPI, or upload it "
                           "as plain text.")
        if doc.kind == "openapi" and not doc.operations:
            return _failed("The API document lists no operations (its \"paths\" section is empty).")
        prompt = build_prompt(request, doc)
        problems: list[str] = []
        flagged: FlowDraftResult | None = None  # a valid draft whose only problem is an undocumented path
        for attempt in range(2):
            text = prompt if not problems else prompt + _correction(problems)
            try:
                data = await self.llm.extract(text)
            except InvalidLLMOutput:
                return _failed("The model did not return a flow. Try again, or describe the journey differently.")
            except Exception as exc:  # rate limit or network, after the client's own retries
                log.warning("flow drafting: model call failed: %s", exc)
                return _failed("ATLAS's AI model is not answering right now (it may be rate-limited). "
                               "Try again in a minute.")
            if isinstance(data.get("error"), str) and data["error"].strip():
                return _failed(data["error"].strip()[:300])
            result, problems, soft = self._read(data, request, doc)
            if not problems and not soft:
                return result
            if not problems:
                flagged = result.model_copy(update={"notes": [*soft, *result.notes][: MAX_NOTES + 3]})
            problems = problems or soft
        if flagged is not None:  # better a draft with flagged paths than none: the user reviews it
            return flagged
        return _failed("The draft did not pass ATLAS's checks: " + "; ".join(problems[:4]))

    def _read(self, data: dict[str, Any], request: FlowDraftRequest, doc: ApiDocument):
        """(result, hard problems, soft problems). Hard: not a valid flow. Soft: a path the document lacks."""
        user = {i.name: i.secret for i in request.inputs}
        inputs, added = [], []
        for item in data.get("inputs") if isinstance(data.get("inputs"), list) else []:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                continue
            name = item["name"].strip()
            if any(i["name"] == name for i in inputs):
                continue
            if name in user:
                secret = user[name]
            else:
                secret = bool(item.get("secret")) or bool(_SECRET_NAME.search(name))
                added.append(name)
            inputs.append({"name": name, "value": "", "secret": secret})  # values are the user's to fill in
        for name, secret in user.items():  # keep the user's inputs even if the draft does not use them
            if not any(i["name"] == name for i in inputs):
                inputs.append({"name": name, "value": "", "secret": secret})
        steps = data.get("steps") if isinstance(data.get("steps"), list) else []
        run = request.current_flow.run if request.current_flow else FlowRun()
        raw = {
            "name": str(data.get("name") or "User flow").strip()[:80] or "User flow",
            "inputs": inputs,
            "steps": [_step(s) for s in steps],
            "run": run.model_dump(mode="json"),
        }
        try:
            flow = UserFlow.model_validate(raw)
        except ValidationError as exc:
            problems = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:6]]
            return None, problems, []
        problems = [message for _, message in flow_problems(flow)]
        soft = []
        if doc.operations:
            soft = [f"Step {i + 1} ({s.method.value} {s.path}) is not an operation in the API document"
                    for i, s in enumerate(flow.steps) if not documented(s.method.value, s.path, doc.operations)]
        notes_in = data.get("step_notes") if isinstance(data.get("step_notes"), list) else []
        step_notes = [str(n).strip()[:200] for n in notes_in[: len(flow.steps)]]
        step_notes += [""] * (len(flow.steps) - len(step_notes))
        notes = [str(n).strip()[:300] for n in (data.get("notes") if isinstance(data.get("notes"), list) else [])]
        if doc.truncated:
            notes.append("The API document was too long to send whole; operations near its end were left out.")
        result = FlowDraftResult(status=FlowDraftStatus.DRAFTED, flow=flow, added_inputs=added,
                                 step_notes=step_notes, notes=[n for n in notes if n][:MAX_NOTES + 1])
        return result, problems, soft


def _step(raw: Any) -> Any:
    """Light clean-up of one model step (method case, missing parts); UserFlow validation does the rest."""
    if not isinstance(raw, dict):
        return raw
    step = {k: raw[k] for k in ("name", "method", "path", "headers", "body", "expect", "extract") if k in raw}
    if isinstance(step.get("method"), str):
        step["method"] = step["method"].upper()
    if isinstance(step.get("name"), str):
        step["name"] = step["name"].strip()[:60]
    if isinstance(step.get("headers"), dict):
        step["headers"] = {str(k): str(v) for k, v in step["headers"].items()}
    elif "headers" in step:
        step["headers"] = {}
    if step.get("extract") is None:
        step.pop("extract", None)
    expect = step.get("expect")
    if isinstance(expect, dict):
        expect = {k: expect[k] for k in ("status", "checks", "max_latency_ms") if k in expect}
        checks = expect.get("checks") if isinstance(expect.get("checks"), list) else []
        expect["checks"] = [_check(c) for c in checks if isinstance(c, dict)]
        step["expect"] = expect
    elif "expect" in step:
        step.pop("expect")
    return step


def _check(raw: dict) -> dict:
    # exists and not_empty take no value; the model often sends "value": null anyway
    keep = ("path", "op") if raw.get("op") in ("exists", "not_empty") else ("path", "op", "value")
    return {k: raw[k] for k in keep if k in raw}


def _correction(problems: list[str]) -> str:
    return ("\n\n## Your previous reply had problems\n\nFix these and return the whole flow again, in the same "
            "format:\n" + "\n".join(f"- {p}" for p in problems[:10]) + "\n")


def _failed(reason: str) -> FlowDraftResult:
    return FlowDraftResult(status=FlowDraftStatus.FAILED, reason=reason)
