# Result Analysis Agent

**Owner:** Yuanke.

This agent helps answer “what did we learn from that run, and what should we try next?” It takes the latest Processor evidence, reads earlier experiments from the same campaign, and returns findings, possible explanations, and suggestions for the planner.

The Coordinator calls it through `POST /internal/v1/analysis`, saves the feedback, and makes it available in planning history. Choose rules mode for offline integration tests or Gemini mode for model-based analysis.

## Try it locally

There are two modes:

- **`rules` (default):** uses the existing rules to explain the latest result. No model key needed, and no model-based comparison with past runs.
- **`gemini`:** sends the latest evidence and campaign history to Gemini for analysis. If the call fails, the response says so; it does not quietly switch to rules.

From the repository root, with Docker running, start an offline stack:

```bash
ATLAS_REQUEST_UNDERSTANDING=rules \
ATLAS_PLANNING=rules \
ATLAS_PROVISIONING=template \
ATLAS_ANALYSIS=rules \
./scripts/start_local.sh
```

To try Gemini for analysis, keep the other modes above and change `ATLAS_ANALYSIS=rules` to `ATLAS_ANALYSIS=gemini`. Put `GEMINI_API_KEY` in `../secrets/atlas.env` (outside the repository), and use the team's existing `GEMINI_MODEL` setting. Please keep keys out of Git.

Check `http://localhost:9100/readyz` to see which mode is actually running. Then run `python3 scripts/smoke_e2e.py` to exercise a campaign. Feedback includes `status`, `mode`, `reason`, and `uncertainties`, so a model failure is visible alongside the result.

## How it fits together

The input and output are `AnalysisContext` and `AnalysisResult` in `atlas_contracts.analysis`. The agent reads MongoDB history through the shared `HistoryReader`; Compose gives it the read-only `atlas_agent_ro` account. The Coordinator still owns database writes and campaign decisions.

The Processor decides numerical SLO results. Analysis explains them: it cannot turn missing measurements into a pass, use PARTIAL evidence as proof of capacity, authorize a run, or stop a campaign. Generated findings must cite supplied experiment IDs. Those checks catch missing or unknown references, but they do not prove every sentence from the model is correct.

Missing or INVALID evidence produces `SKIPPED`. History errors, timeouts, or unusable model responses produce `FAILED`. Workload headers, environment values, and artifact paths are excluded from the model input.

If you are looking for the code:

- `service.py` coordinates history lookup, deadlines, validation, and failure responses.
- `agent.py` calls Gemini through the existing `google-genai` client; `prompts/analyze.md` holds the instructions.
- `history.py` reads campaign history with a row limit and database timeout.
- `basic.py` is the rules backend used for offline tests.

The defaults are a 90-second deadline, 2,048 output tokens, and 20 historical experiments. Set `ATLAS_ANALYSIS_TIMEOUT_SECONDS`, `ATLAS_ANALYSIS_MAX_OUTPUT_TOKENS`, or `ATLAS_ANALYSIS_HISTORY_LIMIT` to adjust them. Compose supplies the MongoDB connection settings. Without a history connection, the agent explains that it only has the latest evidence. `X-Token-Allowance` can further cap output tokens; `X-Campaign-Id`, if supplied, must match the request body.

## Checks you can run

From `src/agents-service`:

```bash
uv sync
uv run pytest tests/unit/test_analysis.py tests/unit/test_agents_api.py -v
```

Unit tests mock Gemini responses and require no API key. They cover the request format, history, token usage, missing evidence, timeouts, bad JSON, experiment references, and API integration.

From `src/coordinator-service`, check the Coordinator-to-agent HTTP integration:

```bash
PYTHONPATH=../agents-service uv run pytest tests/integration/test_analysis_service.py -v
```

Integration verification: a two-round Docker Compose campaign in rules mode with real k6 traffic. Both rounds returned analysis feedback; the second read the first round's evidence, and the Coordinator saved feedback in planning history.

A ten-round local campaign was also run with real Gemini analysis and k6 traffic. Nine analysis calls succeeded; one returned `TIMEOUT`, and the campaign continued. The second round cited the first round's experiment, and successful feedback matched the stored planning history. The planner used rules mode in this check, so it received the feedback but did not use the text recommendations to select rates.
