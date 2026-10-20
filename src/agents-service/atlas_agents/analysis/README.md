# Analysis agent

**Owner:** Yuanke.

## Implemented flow

`POST /internal/v1/analysis` accepts `AnalysisContext` and returns `AnalysisResult` from `atlas_contracts.analysis`. The existing Coordinator route, feedback storage, usage accounting and planning history consume the same contract. The agent never writes campaign state or evidence.

- `service.py`: bounded orchestration, campaign-scoped history, evidence-quality checks, reference validation, and explicit failure results. Missing/INVALID latest evidence is skipped. PARTIAL evidence carries an uncertainty and cannot establish capacity at the offered rate.
- `agent.py` and `prompts/analyze.md`: asynchronous Gemini generation through the team's existing `google-genai` client, structured JSON output, and SDK-reported token usage. Workload headers, environment values and artifact paths are not sent to the model.
- `history.py`: read-only access through the shared MongoDB `HistoryReader`, using Compose's `atlas_agent_ro` account. Queries filter on campaign ID and are bounded by a row limit and database timeout. The latest experiment is not duplicated as historical evidence.
- `basic.py`: the existing deterministic rules backend for explicit offline testing. It is not a Gemini response. A failed Gemini call returns `FAILED`, not a silent rules fallback.

The model interprets evidence and recommends experiments. Numerical SLO outcomes remain the Processor's responsibility; authorization and termination remain with Policy and Coordinator. Reference checks establish which experiments were supplied, not automatic proof that every generated sentence is correct.

## Configuration

The default is `ATLAS_ANALYSIS=rules`, preserving offline startup. Set `ATLAS_ANALYSIS=gemini` to use the model. It requires the same `GEMINI_API_KEY` and `GEMINI_MODEL` configuration as the other agents. Keep keys outside the repository, in `../secrets/atlas.env` relative to the repository root.

From the repository root, with Docker running and a key configured:

```bash
ATLAS_ANALYSIS=gemini ./scripts/start_local.sh
```

For an offline stack, including template provisioning:

```bash
ATLAS_REQUEST_UNDERSTANDING=rules ATLAS_PROVISIONING=template ATLAS_ANALYSIS=rules ./scripts/start_local.sh
```

Other settings: `ATLAS_ANALYSIS_TIMEOUT_SECONDS` (90), `ATLAS_ANALYSIS_MAX_OUTPUT_TOKENS` (2048), `ATLAS_ANALYSIS_HISTORY_LIMIT` (20). Compose supplies `ATLAS_ANALYSIS_MONGO_URL` and `ATLAS_ANALYSIS_MONGO_DATABASE`. Outside Compose, history is optional; unavailable/unconfigured history is reported explicitly. The `X-Token-Allowance` header caps output tokens, and `X-Campaign-Id`, when supplied, must match the body.

The service deadline includes history access, model invocation and SDK retries. Coordinator uses its model-call timeout and does not independently retry analysis HTTP requests. The model's `feedback`, experiment references and uncertainties preserve the existing response shape; `status`, `mode`, `reason` and `usage` identify execution and failures.

## Verification

From `src/agents-service`:

```bash
uv sync
uv run pytest tests/unit/test_analysis.py tests/unit/test_agents_api.py -v
```

Tests use fake Gemini responses to verify structured calls, token limits/usage, missing evidence, PARTIAL quality, history failure, timeouts, bad JSON, invalid references, credential exclusion and API contracts without consuming model quota.

The offline Compose path was also verified with two short real-k6 rounds: analysis returned feedback on both rounds, the second round retrieved earlier evidence with the read-only account, and the Coordinator stored feedback in planning history. This verifies service/database wiring; it does not substitute for a key-enabled Gemini smoke test.

From `src/coordinator-service`, test the real agents-service analysis HTTP route and Coordinator feedback/history integration with a fake model:

```bash
PYTHONPATH=../agents-service uv run pytest tests/integration/test_analysis_service.py -v
```

Configure the existing test database URLs to also run that test against PostgreSQL/MongoDB. For a real load-test campaign with the configured analysis mode, run `python3 scripts/smoke_e2e.py` from the repository root after starting the stack. Inspect `/readyz` on port 9100 for the actual analysis mode and the campaign's feedback response for `status`, `mode`, `reason` and uncertainties.
