# Planning agent

**Owner:** Lareina (Jiayu).

`agent.py` implements the Gemini backend; `service.py` bounds generation, critique and revision. Deterministic checks validate proposals against the shared `atlas_contracts` models. The internal API invokes this component, and the Coordinator persists its returned result.

Current request/result contracts live in `shared/contracts/atlas_contracts/planning.py`. Planning and provisioning run as parallel branches, so provisioning does not depend on the current planning result. The capacity route uses the rules planner; Gemini mode serves the general planning route.

The current implementation uses the Gemini SDK backend in `agent.py` and the
bounded workflow in `service.py`. For HTTP 429/503, each role call retries at
most twice after 2 and 4 seconds. The backend-created SDK client has inner retries
disabled to avoid multiplying attempts. All attempts and backoff remain within
the service's 90-second overall deadline. Invalid output and HTTP 400/401/403/404
are not retried by this backend. Persistent failure returns FAILED; it never
falls back to a fabricated experiment. Retry logs contain role/status/count only,
not API keys or SDK exception text.
