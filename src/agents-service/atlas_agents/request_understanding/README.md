# Request Understanding agent

**Owner:** Jiaqing (Remi). **Design:** [Request Understanding & Validation LLD](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/lld/request.md) ([original on HackMD](https://hackmd.io/XgUbEBolRlCEihf9sVXxpQ?view))

Turns a user's request (free text and/or partial JSON) into one or more `CampaignSpec`s that share one target and one total budget. Gemini only extracts what the user said, returning the complete updated state; plain code merges it with the draft, asks follow-up questions (at most 3 rounds), and fills documented defaults, marked `default` in `field_sources` (defaults table in the LLD). The agent is stateless: the Coordinator passes the draft in `CampaignRequest.draft` and saves the one returned with `INCOMPLETE`. An uploaded image tar or Dockerfile zip arrives in `CampaignRequest.upload`, set only by the Coordinator; a `target.upload` from the model or the user's own JSON is dropped, and the upload's path is never sent to the model.

| File | Purpose |
|---|---|
| `service.py` | `RequestUnderstandingAgent.understand()`: merging, required fields, questions, rounds, defaults and budget split |
| `agent.py` | `GeminiLLM` (prompt in, JSON out; retries 429/503 and non-JSON output) and `build_extract_prompt` |
| `prompts/extract.md` | Extraction rules and few-shot examples |
| `stub.py` | `StubRequestUnderstandingAgent`: always `RESOLVED` with one fixed campaign, for integration without an API key |

Models and the cost rate (`COST_PER_SECOND_USD`, shared with the Request Validator) come from `atlas_contracts.request`.

## Tests

From the repo root (no API key needed; the LLM is faked):

```bash
PYTHONPATH=shared/contracts:src/agents-service \
  uv run --python 3.12 --with pydantic --with pytest python -m pytest src/agents-service/tests/unit

# agent output fed into the Request Validator
PYTHONPATH=shared/contracts:src/agents-service:src/harness-service \
  uv run --python 3.12 --with pydantic --with pytest python -m pytest tests/contracts
```

## Demo with real Gemini

Needs `GEMINI_API_KEY` (optional `GEMINI_MODEL`, default `gemini-3.1-flash-lite`). The validator in the demo really calls the sample service's health check, so start QuickPizza locally first (Docker Desktop must be running):

```bash
docker run --rm -d -p 3333:3333 --name quickpizza ghcr.io/grafana/quickpizza-local:latest
export ATLAS_SAMPLE_ENDPOINTS=http://localhost:3333

PYTHONPATH=shared/contracts:src/agents-service:src/harness-service \
  uv run --python 3.12 --with pydantic --with google-genai \
  python scripts/demo_request.py [--interactive] [--verbose]

docker stop quickpizza   # run the demo again: the first example is now BLOCKED (UNREACHABLE)
```
