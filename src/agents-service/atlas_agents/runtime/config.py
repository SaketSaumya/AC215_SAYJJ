"""agents-service settings (environment variables; see .env.example)."""

import os
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"

# Models with a free tier on the Gemini Developer API (ai.google.dev/gemini-api/docs/pricing, checked 2026-10-18).
# This allowlist limits model selection; it is not a billing or quota guarantee.
FREE_TIER_MODELS = (
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
)


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATLAS_", env_file=".env", extra="ignore")

    # Which implementation each agent uses. "auto": Gemini when GEMINI_API_KEY is set, the model is allowed and a
    # test call at start-up succeeds (a valid key can still be unusable, e.g. no credits), rules otherwise.
    request_understanding: Literal["auto", "gemini", "rules"] = "auto"
    planning: Literal["gemini", "rules"] = "rules"  # Lareina's Gemini prompt covers characterization only, for now
    provisioning: Literal["gemini", "template"] = "gemini"
    provisioning_timeout_seconds: float = Field(default=240, gt=0, le=240, allow_inf_nan=False)
    analysis: Literal["gemini", "rules"] = "rules"
    analysis_timeout_seconds: float = Field(default=90, gt=0, le=240, allow_inf_nan=False)
    analysis_max_output_tokens: int = Field(default=2048, ge=1, le=8192)
    analysis_history_limit: int = Field(default=20, ge=1, le=50)
    analysis_mongo_url: str | None = None
    analysis_mongo_database: str = "atlas"

    llm_provider: Literal["developer", "vertex"] = "developer"
    vertex_project: str | None = None
    vertex_location: str = "global"
    vertex_model: str = "gemini-3.5-flash-lite"

    # Gemini client. Free-tier answers can be slow and rate-limited (429), so timeouts are generous and 429/5xx are
    # retried with exponential backoff (5 s, 10 s, 20 s, ... capped at the max delay).
    gemini_allowed_models: Annotated[tuple[str, ...], NoDecode] = FREE_TIER_MODELS
    gemini_timeout_seconds: float = 90
    gemini_retry_attempts: int = 4
    gemini_retry_initial_delay_seconds: float = 5
    gemini_retry_max_delay_seconds: float = 60

    # Rule-based planner: experiment shape (short runs keep the local demo quick)
    planner_duration_seconds: int = 20
    planner_warmup_seconds: int = 5
    planner_start_rps: int = 50
    planner_precision: float = 0.10

    @field_validator("gemini_allowed_models", mode="before")
    @classmethod
    def _split(cls, value: Any) -> Any:
        return tuple(m.strip() for m in value.split(",") if m.strip()) if isinstance(value, str) else value

    @property
    def gemini_available(self) -> bool:
        if self.llm_provider == "vertex":
            return bool(self.vertex_project and self.vertex_location)
        return bool(os.environ.get("GEMINI_API_KEY"))

    @property
    def gemini_model(self) -> str:
        if self.llm_provider == "vertex":
            return self.vertex_model
        return os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL

    def understanding_mode(self, gemini_problem: str | None = None) -> str:
        """`gemini_problem`: why Gemini failed its start-up check (see `check_gemini`), or None."""
        if self.request_understanding == "auto":
            return "gemini" if self.gemini_available and gemini_problem is None else "rules"
        return self.request_understanding


def gemini_client(settings: AgentSettings, sdk_retries: bool = True) -> Any:
    """A Gemini client with the timeout above. `sdk_retries=False` for callers that own their retry loop (the planning
    backend), so application and SDK retries do not multiply."""
    from google import genai
    from google.genai import types

    if settings.gemini_model not in settings.gemini_allowed_models:
        raise ValueError(f"GEMINI_MODEL {settings.gemini_model!r} is not allowed by the configured model allowlist")
    retry = types.HttpRetryOptions(
        attempts=settings.gemini_retry_attempts if sdk_retries else 1,
        initial_delay=settings.gemini_retry_initial_delay_seconds,
        max_delay=settings.gemini_retry_max_delay_seconds,
        http_status_codes=[408, 429, 500, 502, 503, 504],
    )
    options = types.HttpOptions(timeout=int(settings.gemini_timeout_seconds * 1000), retry_options=retry)
    if settings.llm_provider == "vertex":
        if not settings.gemini_available:
            raise ValueError("Vertex requires ATLAS_VERTEX_PROJECT and ATLAS_VERTEX_LOCATION")
        return genai.Client(
            vertexai=True, project=settings.vertex_project, location=settings.vertex_location, http_options=options
        )
    if not settings.gemini_available:
        raise ValueError("Gemini requires GEMINI_API_KEY; select rules/template modes for offline tests")
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=options)


def check_gemini(settings: AgentSettings) -> str | None:
    """One tiny generation call. None when Gemini answers, otherwise why not (key, model, billing, quota, network)."""
    if not settings.gemini_available:
        return (
            "Vertex project/location is not configured"
            if settings.llm_provider == "vertex"
            else "GEMINI_API_KEY is not set"
        )
    try:
        client = gemini_client(settings)
        client.models.generate_content(model=settings.gemini_model, contents="Reply with the word ok.")
        return None
    except Exception as exc:  # any failure means: do not route requests to Gemini
        return f"{type(exc).__name__}: {str(exc)[:200]}"
