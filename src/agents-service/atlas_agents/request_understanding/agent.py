"""Gemini call for Request Understanding: a prompt goes in, a JSON object comes out.

Everything else (merging, required fields, defaults, rounds) is plain code in service.py.
"""

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Protocol

from atlas_contracts.request import RequestDraft

DEFAULT_MODEL = "gemini-3.1-flash-lite"
EXTRACT_PROMPT = Path(__file__).parent / "prompts" / "extract.md"
EXTRACT_TEMPLATE = EXTRACT_PROMPT.read_text()  # read once, not on every round
_USER_MESSAGE_TAG = re.compile(r"</?\s*user_message\s*>", re.IGNORECASE)


def build_extract_prompt(draft: RequestDraft | None, message: str) -> str:
    # The upload's server path is not the model's business (and it may not set one), so it is left out.
    target = {k: v for k, v in draft.target.items() if k != "upload"} if draft else {}
    # A user flow stays out of the prompt: its inputs may be credentials, and the model never edits it
    # (service.py carries it over from the draft).
    specs = [{k: v for k, v in spec.items() if k != "flow"} for spec in draft.specs] if draft else []
    state: dict[str, Any] = {"target": target, "specs": specs}
    if draft and draft.total_budget_usd is not None:
        state["total_budget_usd"] = draft.total_budget_usd
    values = {
        "draft": json.dumps(state),
        "questions": json.dumps(draft.questions if draft else []),
        "message": _strip_user_message_tags(message),
    }
    # One pass, so a placeholder inside a filled-in value is never expanded.
    return re.sub(r"\{\{(draft|questions|message)\}\}", lambda m: values[m.group(1)], EXTRACT_TEMPLATE)


def _strip_user_message_tags(message: str) -> str:
    """The message sits between <user_message> tags, so it must not be able to open or close them.
    Repeat until nothing changes: removing one tag can join the pieces of another."""
    while True:
        cleaned = _USER_MESSAGE_TAG.sub("", message)
        if cleaned == message:
            return cleaned
        message = cleaned


class LLM(Protocol):
    async def extract(self, prompt: str) -> dict[str, Any]: ...


class InvalidLLMOutput(Exception):
    """The model did not return a JSON object, even after one retry."""


RETRYABLE_CODES = {429, 503}  # RESOURCE_EXHAUSTED (rate limit), UNAVAILABLE (overloaded)
RETRY_DELAYS_SEC = (2, 4)


class GeminiLLM:
    def __init__(self, model: str | None = None, client: Any = None, sleep: Any = asyncio.sleep) -> None:
        from atlas_agents.runtime.config import AgentSettings, gemini_client

        settings = AgentSettings()
        self.model = model or settings.gemini_model
        if client is None:
            client = gemini_client(settings, sdk_retries=False)
        self.client = client
        self.sleep = sleep  # replaced in tests so they don't wait

    async def extract(self, prompt: str) -> dict[str, Any]:
        # Retry once on output that is not a JSON object.
        for _ in range(2):
            response = await self._generate(prompt)
            data = _parse(response.text)
            if data is not None:
                return data
        raise InvalidLLMOutput(f"{self.model} did not return a JSON object")

    async def _generate(self, prompt: str) -> Any:
        # Retry temporary errors, waiting longer each time; any other error propagates.
        for delay in (*RETRY_DELAYS_SEC, None):
            try:
                return await self.client.aio.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config={"response_mime_type": "application/json", "temperature": 0.1},
                )
            except Exception as e:
                if delay is None or getattr(e, "code", None) not in RETRYABLE_CODES:
                    raise
                await self.sleep(delay)


def _parse(text: str | None) -> dict[str, Any] | None:
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None
