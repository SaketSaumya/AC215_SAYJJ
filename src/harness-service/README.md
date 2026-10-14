# Harness service

**Owner:** Each harness component owner; shared service integration owner to be confirmed.

One container for Request Validator, Policy Validator, Provisioning Worker, Experiment Executor and Result Processor. Internal API invoked by the coordinator. Owns Kubernetes operations and operation-state persistence.

This is a folder scaffold, not a running service. See [the layout guide](../../docs/design/code-structure.md). Add this service's `pyproject.toml`, dependency lockfile, entrypoint and `Dockerfile` here when implementing its runtime. Docker builds will use the repository root as context to include shared packages.

Source: `atlas_harness/`. Tests: `tests/unit/` and `tests/integration/`. Do not import another service's source package.
