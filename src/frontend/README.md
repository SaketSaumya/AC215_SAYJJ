# Frontend

**Owner:** Everyone, with component panels owned by their component lead.

Reflex UI. Calls the coordinator public API; never calls agents or harness directly.

This is a folder scaffold, not a running service. See [the layout guide](../../docs/design/code-structure.md). Add this service's `pyproject.toml`, dependency lockfile, entrypoint and `Dockerfile` here when implementing its runtime. Docker builds will use the repository root as context to include shared packages.

Source: `atlas_ui/`. Tests: `tests/unit/` and `tests/integration/`. Do not import another service's source package.
