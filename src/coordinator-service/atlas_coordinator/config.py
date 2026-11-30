"""Service settings, read from environment variables prefixed ATLAS_ (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATLAS_", env_file=".env", extra="ignore")

    # Storage: "memory" (lost on restart) or "database" (PostgreSQL for campaign state + MongoDB evidence store)
    store: Literal["memory", "database"] = "memory"
    postgres_url: str = "postgresql+asyncpg://atlas:atlas@localhost:5432/atlas"
    mongo_url: str = "mongodb://atlas:atlas@localhost:27017/atlas?authSource=atlas"
    mongo_database: str = "atlas"
    migrate_on_start: bool = False  # local convenience; in Compose the `migrate` service runs the migrations
    history_limit: int = 20  # experiments in the Planning Agent's history

    # Other services. Services listed in stub_services are answered by built-in stubs instead of HTTP.
    agents_url: str = "http://agents-service:9100"
    harness_url: str = "http://harness-service:9200"
    stub_services: str = "agents,harness"  # comma-separated: "", "agents", "harness" or "agents,harness"
    strict_contracts: bool = False  # True: replies that do not match the draft messages raise instead of passing

    # Workflow runtime
    workflow_enabled: bool = True  # run the background workflow loop inside this container
    worker_id: str = "coordinator-1"
    workflow_concurrency: int = Field(default=4, ge=1, le=32)  # campaign steps per coordinator
    poll_interval_seconds: float = 1.0
    lease_seconds: float = Field(default=60.0, gt=0, allow_inf_nan=False)
    readiness_poll_seconds: float = 5.0
    run_poll_seconds: float = 5.0
    default_retry_after_seconds: float = 30.0

    # Bounds from the workflow (workflow.md §5); platform limits will move to the Policy Validator's policy file
    max_understanding_rounds: int = 4  # the agent answers UNSUPPORTED after 3 rounds of questions
    max_replans: int = 3
    max_provision_attempts: int = 2
    max_run_attempts: int = 2
    max_failed_experiments_in_a_row: int = 2
    default_token_allowance: int = 20000

    # Defaults the shared CampaignSpec does not carry
    provisioning_backend: Literal["compose", "kubernetes"] = "compose"
    target_namespace: str = "atlas-targets"
    service_cpu: float = 0.5  # ServiceResources for the service under test (Akul's worker defaults)
    service_memory_mb: int = 256
    capacity_precision: float = 0.10  # stop rule 3: (upper - lower) / lower <= precision
    min_valid_experiments: int = 3

    upload_root: str = "runtime-artifacts/uploads"

    # Public API
    dev_user_id: str = "dev-user"
    dev_user_email: str = "dev@atlas.local"
    dev_user_role: str = "user"  # set to "admin" to use the admin endpoints in development
    cors_origins: str = "http://localhost:3000"

    # Sign-in. "dev" trusts the X-Dev-User / X-Dev-Role headers (local work, tests, Compose). "google" verifies a
    # Google ID token, keeps a server-side session in an HttpOnly cookie and ignores the X-Dev-* headers
    # (atlas_coordinator.auth).
    auth_mode: Literal["dev", "google"] = "dev"
    google_client_id: str = ""  # the OAuth client's ID; public, not a secret
    public_origins: str = ""  # comma-separated exact origins the UI is served from; other Origins cannot write
    admin_emails: str = ""  # comma-separated; only addresses Google is authoritative for count
    allowed_sign_in: str = ""  # emails or @domain (a Google Workspace domain); empty: any verified Google account
    service_sign_in: str = ""  # service-account emails that may sign in without a nonce (the public smoke test)
    session_hours: float = Field(default=12, gt=0)  # absolute session lifetime
    session_idle_minutes: float = Field(default=60, gt=0)  # a session unused this long ends
    sign_in_per_minute: int = Field(default=10, ge=1)  # per client address, on POST /auth/google
    trusted_proxy_hops: int = Field(default=0, ge=0)  # proxies that append to X-Forwarded-For; 0: use the peer address

    @model_validator(mode="after")
    def _google_mode_needs_a_client(self) -> "Settings":
        if self.auth_mode == "google":
            missing = [name for name in ("google_client_id", "public_origins") if not getattr(self, name).strip()]
            if missing:
                names = ", ".join(f"ATLAS_{name.upper()}" for name in missing)
                raise ValueError(f"ATLAS_AUTH_MODE=google needs {names}")
        return self

    @property
    def default_service(self) -> dict:
        return {"cpu": float(self.service_cpu), "memory_mb": int(self.service_memory_mb)}

    @property
    def stubbed(self) -> set[str]:
        return {name.strip() for name in self.stub_services.split(",") if name.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
