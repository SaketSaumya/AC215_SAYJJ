# Agents service

For GKE startup/model-error log queries and Cloud Logging verification, see the [logging guide](../../docs/ms3/logging.md).

**Owner:** Each agent owner (Remi, Lareina, Akul, Yuanke); service runtime integration by Saumya for MS2.

One container for the four reasoning agents. Internal API on port 9100, called only by the coordinator. It never writes campaign state, never touches Docker, and reads analysis history with a read-only database account. Gemini modes also need an API key.

## What runs

| Route (`POST`) | Agent (owner) | Implementation in MS2 |
|---|---|---|
| `/internal/v1/request-understanding` | Request Understanding (Remi), `atlas_agents/request_understanding` | Remi's `RequestUnderstandingAgent`. Its model call is Gemini when `GEMINI_API_KEY` is set, otherwise `RuleBasedExtractor` (`runtime/rules.py`), which extracts only what the text states (image or URL, port, `METHOD /path`, p95/p99 in ms, error %, `at N rps`, `$` budget). Remi's code still merges the draft, asks the clarification questions and applies defaults. |
| `/internal/v1/planning` | Experiment Planning (Lareina), `atlas_agents/planning` | Lareina's `ExperimentPlanningAgent` with its bounded critic loop and proposal checks. The backend is `RuleBasedPlanningBackend` by default: bisection over `PlanningContext.history` in whole requests per second (start 50, double while passing, halve while failing, then bisect until the interval is within `ATLAS_PLANNER_PRECISION` or 1 rps), never repeating a rate the Policy Validator rejected. It stops after the first experiment whose responses are at least 90% HTTP 4xx other than 408/429 (`status_codes` in the history): the request itself is wrong, and no rate can fix that. `ATLAS_PLANNING=gemini` switches to her Gemini backend (characterization objectives only, for now). |
| `/internal/v1/provisioning` | Provisioning (Akul), `atlas_agents/provisioning` | Akul's `ProvisioningAgent` with `GeminiGenerator` by default; `ATLAS_PROVISIONING=template` explicitly selects deterministic manifests for offline tests. The harness checks the file again before deploying it. |
| `/internal/v1/analysis` | Result Analysis (Yuanke) | Reads campaign evidence and returns findings, hypotheses, and suggestions. Feedback is saved in planning history; the rules planner uses numerical observations, while the Gemini planner also receives the analysis text. Defaults to `rules` for offline testing; `ATLAS_ANALYSIS=gemini` enables structured Gemini analysis with history, deadlines, and explicit failure results. See the [analysis guide](atlas_agents/analysis/README.md) for setup and checks. |

`GET /healthz` is liveness; `GET /readyz` also reports which implementation each agent uses.

## Run it

In Compose (the normal way) it starts with the rest of the stack: [docs/user-manual.md](../../docs/user-manual.md). On its own:

```bash
cd src/agents-service
uv sync
uv run python -m atlas_agents            # http://localhost:9100/readyz
uv run pytest                            # unit tests (rules, API routes, the agents' own tests)
```

Settings (`.env.example`, `ATLAS_` prefix):

| Variable | Default | Meaning |
|---|---|---|
| `ATLAS_REQUEST_UNDERSTANDING` | `auto` | `auto`: Gemini when `GEMINI_API_KEY` is set and one test call at start-up succeeds, rules otherwise (`/readyz` then shows `gemini_unavailable` with the reason, such as no credits); or force `gemini` / `rules` |
| `ATLAS_PLANNING` | `rules` | `rules` or `gemini` |
| `ATLAS_PROVISIONING` | `gemini` | Gemini generates Compose; `template` is an explicit offline test mode, never a fallback |
| `ATLAS_ANALYSIS` | `rules` | `rules` explains the latest result without a key; `gemini` analyzes it with campaign history. |
| `ATLAS_PROVISIONING_TIMEOUT_SECONDS` | `240` | Overall generation deadline, including retries; may be shortened but cannot exceed 240 seconds |
| `ATLAS_PLANNER_DURATION_SECONDS`, `ATLAS_PLANNER_WARMUP_SECONDS` | `20`, `5` | measurement and warm-up per experiment (rule-based planner) |
| `ATLAS_PLANNER_START_RPS`, `ATLAS_PLANNER_PRECISION` | `50`, `0.10` | first rate tried; stop when the capacity interval is this narrow |
| `GEMINI_API_KEY` | unset | keep the key outside the repository: `../secrets/atlas.env` (Compose reads it if present) or your shell |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | must be in `ATLAS_GEMINI_ALLOWED_MODELS`, which defaults to the models with a free tier (pricing page, 2026-10-18); any other model is refused, so a typo can never run up a bill |
| `ATLAS_GEMINI_TIMEOUT_SECONDS` | `90` | per model call; free-tier answers can be slow |
| `ATLAS_GEMINI_RETRY_ATTEMPTS`, `ATLAS_GEMINI_RETRY_INITIAL_DELAY_SECONDS`, `ATLAS_GEMINI_RETRY_MAX_DELAY_SECONDS` | `4`, `5`, `60` | 408, 429 (free-tier rate limit) and 5xx are retried with exponential backoff (5 s, 10 s, 20 s). Provisioning and planning disable SDK retries because their adapters already retry; provisioning also has an overall deadline |

Docker builds use the repository root as context (`src/agents-service/Dockerfile`) so the image includes `shared/contracts` and the shared persistence client used to read analysis history. Source: `atlas_agents/`. Tests: `tests/unit/` and `tests/integration/`. Do not import another service's source package.

For keyless Gemini calls through Vertex AI on GKE, see
[Vertex setup and verification](../../docs/ms3/vertex-ai.md). All four agents use
one provider factory; the local Developer API setup remains supported.
