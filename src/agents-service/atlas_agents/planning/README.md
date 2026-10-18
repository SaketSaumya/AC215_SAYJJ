# Planning agent

**Owner:** Lareina (Jiayu).

Add `agent.py` for the ADK agent, component logic, and deterministic checks here. Keep prompts under `prompts/`. Import input/output models from `atlas_contracts`; do not duplicate schemas. The internal API invokes this component, and the coordinator persists its returned result.

Contract details remain in `docs/design/contracts.md` and unresolved decisions in `docs/design/open-issues.md`. The provisioning branch cannot depend on the current planning result.

The current implementation uses the Gemini SDK backend in `agent.py` and the
bounded workflow in `service.py`. For HTTP 429/503, each role call retries at
most twice after 2 and 4 seconds. The backend-created SDK client has inner retries
disabled to avoid multiplying attempts. All attempts and backoff remain within
the service's 90-second overall deadline. Invalid output and HTTP 400/401/403/404
are not retried by this backend. Persistent failure returns FAILED; it never
falls back to a fabricated experiment. Retry logs contain role/status/count only,
not API keys or SDK exception text.
