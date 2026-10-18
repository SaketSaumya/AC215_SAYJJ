"""Gemini backend for the planning workflow."""

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from atlas_contracts.planning import (
    Critique,
    PlanningContext,
    PlanningDecision,
)

PROMPTS_DIR = Path(__file__).parent / "prompts"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
RETRYABLE_CODES = {429, 503}
RETRY_DELAYS_SECONDS = (2, 4)
logger = logging.getLogger(__name__)

DECISION_ADAPTER = TypeAdapter(PlanningDecision)
CRITIQUE_ADAPTER = TypeAdapter(Critique)


class GeminiPlanningBackend:
    def __init__(
        self,
        model: str | None = None,
        client: Any = None,
        sleep: Any = asyncio.sleep,
    ):
        self.model = model or os.environ.get(
            "GEMINI_MODEL", DEFAULT_MODEL
        )

        self.prompts = {
            name: (PROMPTS_DIR / f"{name}.md").read_text(
                encoding="utf-8"
            )
            for name in ("plan", "critique", "revise")
        }

        if client is None:
            from google import genai

            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError("Set GEMINI_API_KEY before using Gemini.")

            # Own the retry limit here instead of multiplying application and
            # SDK retries. The service's overall deadline remains authoritative.
            client = genai.Client(api_key=api_key, http_options={"retry_options": {"attempts": 1}})

        self.client = client
        self.sleep = sleep

    async def generate(
        self,
        context: PlanningContext,
    ) -> PlanningDecision:
        return await self._call(
            prompt_name="plan",
            payload={
                "context": context.model_dump(mode="json"),
            },
            adapter=DECISION_ADAPTER,
        )

    async def review(
        self,
        context: PlanningContext,
        decision: PlanningDecision,
    ) -> Critique:
        return await self._call(
            prompt_name="critique",
            payload={
                "context": context.model_dump(mode="json"),
                "decision": decision.model_dump(mode="json"),
            },
            adapter=CRITIQUE_ADAPTER,
        )

    async def revise(
        self,
        context: PlanningContext,
        decision: PlanningDecision,
        critique: Critique,
    ) -> PlanningDecision:
        return await self._call(
            prompt_name="revise",
            payload={
                "context": context.model_dump(mode="json"),
                "decision": decision.model_dump(mode="json"),
                "critique": critique.model_dump(mode="json"),
            },
            adapter=DECISION_ADAPTER,
        )

    async def _call(
        self,
        prompt_name: str,
        payload: dict,
        adapter: TypeAdapter,
    ):
        prompt = (
            self.prompts[prompt_name]
            + "\n\nInput JSON data:\n"
            + json.dumps(payload, ensure_ascii=False, allow_nan=False)
        )

        for attempt in range(len(RETRY_DELAYS_SECONDS) + 1):
            try:
                response = await self.client.aio.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "temperature": 0.1,
                    },
                )
            except Exception as exc:
                code = getattr(exc, "code", None)
                if code not in RETRYABLE_CODES or attempt == len(RETRY_DELAYS_SECONDS):
                    raise
                delay = RETRY_DELAYS_SECONDS[attempt]
                # Do not print SDK exception text, prompts, or credentials.
                logger.warning(
                    "Gemini role=%s http_status=%s retry=%d/%d delay=%ss",
                    prompt_name, code, attempt + 1, len(RETRY_DELAYS_SECONDS), delay,
                )
                await self.sleep(delay)
                continue
            # Invalid JSON/schema output is not a transient HTTP error.
            return adapter.validate_json(response.text or "")
