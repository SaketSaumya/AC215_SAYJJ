"""harness-service settings (environment variables; see .env.example)."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class HarnessSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATLAS_", env_file=".env", extra="ignore")

    # Where deployments, k6 runs and policy decisions are kept. In a container this must be a host directory
    # mounted at the same absolute path: the k6 container bind-mounts its run folder by path (see Compose).
    runtime_dir: Path = Path("runtime-artifacts").resolve()
    k6_image: str = "grafana/k6:1.0.0"
    k6_cpu: float = 1.0
    k6_memory_mb: int = 512
    probe_mode: str = "network"  # readiness checks over the atlas-local network (the harness container joins it)
    readiness_timeout_seconds: float = 90
    max_service_cpu: float = 4
    max_service_memory_mb: int = 4096
    max_concurrent_runs: int = 1  # one k6 generator at a time on a laptop
    probe_endpoints: bool = True  # Request Validator: health-check endpoint targets
    # Whether administrators may add and remove running endpoints from ATLAS (Settings → Allowed endpoints). Turn it
    # off where sign-in does not verify who an administrator is; ATLAS_ALLOWED_ENDPOINTS always applies.
    endpoint_allowlist_editable: bool = True

    # Executor backend: "docker" (local Compose milestone) or "kubernetes" (GKE; k6 runs as a Job).
    provisioning_backend: Literal["compose", "kubernetes"] = "compose"
    target_namespace: str = "atlas-targets"
    target_readiness_timeout_seconds: float = 180
    executor_backend: Literal["docker", "kubernetes"] = "docker"
    k8s_namespace: str = "atlas"
    k8s_job_service_account: str = "atlas-artifacts"  # Workload Identity: create/read on the artifact bucket
    artifact_bucket: str = "atlas-513600-artifacts"
    artifact_prefix: str = "campaigns"
    gcp_project: str | None = "atlas-513600"
    k8s_overhead_seconds: float = 180  # Pod scheduling (Autopilot) + upload, on top of the load duration
