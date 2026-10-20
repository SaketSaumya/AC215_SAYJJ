# Result Processor

**Owner:** Yuanke.

## Integration status

The current version is available on `main` for team end-to-end testing. Core processing and missing-data handling are implemented; this is an initial integration version. Follow-up updates will refine measurement-quality checks, including sample-size requirements and generator-limitation detection, while the team tests the existing workflow.

## Current implementation

`k6.py` processes raw k6 artifacts deterministically, without an LLM. The harness exposes it through `POST /internal/v1/evidence`, called by the Coordinator.

- Read plain or gzip-compressed k6 NDJSON. Use `phase=measurement` HTTP samples, excluding warm-up, to compute p95/p99 latency, error rate, achieved RPS, and HTTP status counts. Achieved RPS uses the configured measurement duration.
- Keep execution status, evidence quality (`VALID`, `PARTIAL`, `INVALID`), and SLO outcomes separate. Missing, unreadable, or malformed artifacts produce `INVALID` evidence. Missing or incomplete metric samples make the affected SLO `NOT_EVALUATED`, with `observed: null`, rather than assuming zero or declaring PASS/FAIL.
- Preserve usable metrics when another metric is unavailable. Runs with incomplete metric streams or achieved RPS below 90% of offered RPS are marked `PARTIAL`; this is a basic quality check, not a complete statistical validity guarantee.
- Restrict input paths to the configured artifact root. Cache processed evidence in `evidence.json`, compress successfully processed raw JSON, and leave damaged input untouched for investigation or retry.
- Retain experiment/run identifiers, artifact-derived status counts, and measurement details. Downstream analysis handles unknown SLO values, and planning history does not turn a partial set of passing SLOs into an overall pass.

## Input, output, and persistence

The current Python entry point is `process(request, artifacts_root)`. The request includes campaign/experiment/run identifiers, an execution-result summary with artifact paths, and the experiment and campaign specifications. The returned evidence includes quality issues, SLO results, offered/achieved rates, and available metrics. Early failures return a smaller `INVALID` result without the optional measurement details.

The current integration uses the Coordinator's draft evidence messages. The Processor writes its local evidence cache; the Coordinator currently persists campaign state to PostgreSQL and experiment/evidence documents to MongoDB.

## Verification

From `src/harness-service`:

```bash
uv run pytest tests/unit/test_k6_result_processor.py -v
```

Processor tests cover warm-up exclusion, SLO boundaries, zero versus missing error samples, incomplete sample populations, missing/malformed/unreadable artifacts, damaged gzip input, invalid values, cache recovery, and unsuccessful runs. Related compatibility tests are in `src/agents-service/tests/unit/test_agent_rules.py` and `src/coordinator-service/tests/unit/test_history.py`.

The latest local real-k6 Compose smoke test passed after integration with `main`, using rule-based agents and template provisioning: ten experiment rounds completed, with report, planner history, and event-log checks passing. The campaign exhausted its budget and reported a lower bound of 100 RPS, rather than a converged capacity interval. Gemini mode was not exercised. The smoke test covers the successful end-to-end path; malformed-data cases are covered by unit tests.

With the Compose stack running, repeat the end-to-end check from the repository root:

```bash
python3 scripts/smoke_e2e.py
```
