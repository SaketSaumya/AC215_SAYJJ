# Coordinator service

**Owner:** Saumya; public router files remain owned by the corresponding component leads.

One container for the public FastAPI API and deterministic campaign orchestration. API handlers record user intent; the workflow loop owns agent/harness calls through internal HTTP clients. Runs planning and provisioning in parallel and joins their results.

This is a folder scaffold, not a running service. See [the layout guide](../../docs/design/code-structure.md). Add this service's `pyproject.toml`, dependency lockfile, entrypoint and `Dockerfile` here when implementing its runtime. Docker builds will use the repository root as context to include shared packages.

Source: `atlas_coordinator/`. Tests: `tests/unit/` and `tests/integration/`. Do not import another service's source package.
