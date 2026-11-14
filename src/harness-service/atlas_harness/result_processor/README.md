# Result Processor

**Owner:** Yuanke.

This component turns k6's raw measurements into a result the rest of ATLAS can use: how fast the service responded, how many requests failed, whether the requested load was delivered, and whether the measured SLOs passed.

The Coordinator calls `POST /internal/v1/evidence` after execution. Processing is deterministic Python code; Gemini interprets the result later in the [Analysis Agent](../../../agents-service/atlas_agents/analysis/README.md).

## From raw data to evidence

`k6.py` reads plain or gzip-compressed k6 NDJSON. HTTP measurements must have `phase=measurement`, so warm-up requests do not affect latency, error rate, achieved RPS, or HTTP status counts.

It computes p95/p99 latency using nearest rank, the error rate, and achieved RPS over the configured measurement duration. Dropped iterations are reported across the whole artifact, including warm-up.

Execution status, evidence quality, and SLO outcomes are separate:

- `VALID`: usable, complete metric streams with at least 90% of the offered RPS delivered.
- `PARTIAL`: requests were measured, but metric streams are incomplete or achieved RPS is below 90% of offered RPS. Available observations are retained; this does not prove capacity at the offered rate.
- `INVALID`: the execution was unsuccessful, artifacts could not be read, or no measurement requests were found.

A configured SLO gets `PASS`, `FAIL`, or `NOT_EVALUATED`. Missing or incomplete samples leave the affected observation as `null`, rather than treating it as zero or success. INVALID evidence does not support a numerical pass/fail verdict. Other complete metrics remain usable when one metric is missing.

These quality checks describe data completeness and load delivery; they are not a statistical confidence guarantee or a diagnosis of generator versus service limitations.

## Input, output, and storage

The Python entry point is `process(request, artifacts_root)`. The request supplies campaign/experiment/run IDs, the execution result and raw artifact path, and the experiment and campaign specifications. Current evidence request/reply models live in `atlas_coordinator.messages`.

The response includes quality and issues, SLO results, offered/achieved RPS, and available measurements. Successful parsing also adds request counts, HTTP status counts, dropped iterations, and measurement duration. Early INVALID responses have fewer measurement fields.

Only paths inside the artifact root are read. Results are cached in `evidence.json`; successfully processed raw JSON is compressed to gzip. Corrupt caches can be rebuilt from raw data, and damaged input is retained for investigation. A cache cannot override an unsuccessful execution status.

The Processor returns evidence to the Coordinator, which writes campaign state to PostgreSQL and experiment/evidence documents to MongoDB. The local cache is not a separate database writer.

## Raw metrics from the artifact bucket

On the Kubernetes backend the Executor uploads each run's files to GCS and reports their `gs://` locations in `result.remote_artifacts`, next to the local paths in `result.artifacts`. Two things follow from that (owner: Saumya; details in [metrics storage and result processing](../../../../docs/ms3/metrics-and-results.md)):

- `retrieval.py` runs before `process` on every evidence request. When the local raw file is missing, it downloads the bucket copy and processing continues as usual. It accepts only a `metrics.json.gz` object under the harness's configured bucket and prefix. An object that does not exist leads to `INVALID` evidence; a bucket that cannot be read is answered with HTTP 503 so the Coordinator retries.
- The evidence carries an `artifacts` block with the `gs://` references, also for failed runs, so a stored result points to its raw data and logs.

Local Docker runs have no bucket and are processed exactly as before.

## Checks you can run

From `src/harness-service`:

```bash
uv sync
uv run pytest tests/unit/test_k6_result_processor.py tests/unit/test_result_retrieval.py -v
```

`tests/unit/test_result_retrieval.py` covers the bucket path, including processing the raw output of the campaign verified on GKE.

Tests cover warm-up exclusion, SLO boundaries, missing versus zero error samples, incomplete streams, malformed artifacts, invalid sample values, path restrictions, gzip input, cache recovery, and unsuccessful runs. Compatibility checks also live in `tests/unit/test_agent_rules.py` under agents-service and `tests/unit/test_history.py` under coordinator-service.

With the stack running, start a real-k6 campaign from the repository root:

```bash
python3 scripts/smoke_e2e.py
```

A local ten-round campaign with Gemini analysis completed with the report, history, and event-log checks passing. Nine analysis calls succeeded and one timed out; the campaign continued. The final report recorded a capacity lower bound of 100 RPS after the budget was exhausted, rather than a converged estimate. Policy rejection and missing-metric regression checks also passed.
