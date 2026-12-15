# Internal agents API

`app.py` exposes health/readiness and internal request-understanding, flow-drafting, planning, provisioning and analysis routes. Its `_agents()` factory selects the configured rules/template or Gemini backends. Requests and replies use the shared contracts; component services enforce their own deadlines and validation.

See [service setup and endpoints](../../README.md) and [API contract tests](../../tests/unit/test_agents_api.py). The Coordinator calls this internal API; the browser does not.
