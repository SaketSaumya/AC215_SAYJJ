# Metrics storage and result processing

How a run's raw k6 output is stored, turned into evidence, and connected to the campaign record, the evidence store and the analysis that follows. Owner: Saumya. The upload is part of the [Kubernetes Executor](../../src/harness-service/atlas_harness/executor/k6/README.md) (Remi); the bucket and its identity are in the [artifact storage setup](../../infra/kubernetes/artifacts/README.md) (Yuanke).

## Flow

```mermaid
flowchart LR
    J[k6 Job<br/>Kubernetes] -- "summary, metrics.json.gz,<br/>logs, exit_code" --> B[("GCS bucket<br/>campaigns/&lt;campaign&gt;/runs/&lt;run&gt;/&lt;token&gt;/")]
    B -- download --> H[Harness run folder<br/>working copy]
    H --> X[Executor<br/>ExecutionRecord]
    X -- "artifacts: local paths<br/>remote_artifacts: gs:// URIs" --> C[Coordinator]
    C -- "POST /internal/v1/evidence" --> R[Result Processor]
    B -. "fetched when the local<br/>copy is missing" .-> R
    R -- "evidence + artifacts" --> C
    C --> P[("PostgreSQL<br/>campaign record")]
    C --> M[("MongoDB<br/>experiments")]
    M --> A[Planning history<br/>and analysis]
```

1. The k6 Job writes its files to the bucket under a prefix that is unique to the run attempt, and uploads `exit_code` last as the completion marker.
2. The Executor downloads the files into the harness run folder and returns an `ExecutionRecord`. `result.artifacts` holds the local paths; `result.remote_artifacts` holds the `gs://` location of each uploaded file.
3. The Coordinator keeps the record as the run summary and sends it to the Result Processor with the experiment and campaign specs.
4. The Result Processor reads the raw metrics. If the local file is no longer there, it first fetches the bucket copy named in `remote_artifacts`.
5. The evidence it returns carries the measurements, the quality, the SLO results and an `artifacts` block with the `gs://` references.
6. The Coordinator stores the run summary and the evidence in the campaign record (PostgreSQL) and mirrors them into the experiment document (MongoDB), which planning history and the analysis agent read.

## Where each piece is stored

| Data | Store | Location |
|---|---|---|
| Raw k6 points, summary, stdout, stderr, exit code | GCS | `gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/` |
| Working copy of those files, `record.json`, `evidence.json` cache | Harness volume | `<ATLAS_RUNTIME_DIR>/executor/runs/<key>/` |
| Run summary, including `result.remote_artifacts` | PostgreSQL and MongoDB | `experiments[].runs[]` in the campaign record and in the `experiments` collection |
| Evidence, including `artifacts` | PostgreSQL and MongoDB | `experiments[].evidence` in the campaign record and in the `experiments` collection |

The harness volume is a working copy. The bucket holds the durable raw data, and the two databases hold the durable results together with the references back to that data.

## What a stored run looks like

```json
{
  "run_id": "3ede8d1e-…",
  "status": "SUCCEEDED",
  "result": {
    "exit_code": 0,
    "artifacts": {
      "raw_metrics": "/atlas-runtime/executor/runs/<key>/metrics.json.gz",
      "summary": "/atlas-runtime/executor/runs/<key>/summary.json"
    },
    "remote_artifacts": {
      "raw_metrics": "gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/metrics.json.gz",
      "summary": "gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/summary.json",
      "stdout": "gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/stdout.log"
    }
  }
}
```

and its evidence:

```json
{
  "execution_status": "SUCCEEDED",
  "quality": {"status": "VALID", "issues": []},
  "slo_results": [{"slo": "p95_latency_ms", "limit": 300, "observed": 0.9701, "status": "PASS"}],
  "offered_rps": 10, "achieved_rps": 10, "requests": 100, "status_codes": {"200": 100},
  "artifacts": {
    "raw_metrics": "gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/metrics.json.gz",
    "summary": "gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/summary.json",
    "stdout": "gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/<token>/stdout.log"
  }
}
```

`remote_artifacts` is optional in the contract. Local Docker runs have none, and records written before the field existed remain valid.

## Retrieval rules

The retrieval step is in [`result_processor/retrieval.py`](../../src/harness-service/atlas_harness/result_processor/retrieval.py) and runs before the Processor on every `POST /internal/v1/evidence`.

| Situation | Result |
|---|---|
| The local raw file exists, or an `evidence.json` the Processor can reuse | Used as it is. The bucket is not contacted. |
| The local raw file is missing and `evidence.json` is damaged | The damaged cache is ignored: the object is downloaded, processed, and the cache rewritten. |
| The local file is missing and the run has a `gs://` reference | The object is downloaded to the recorded path and processed. |
| The recorded local path is outside the harness's runtime directory | The object is downloaded under `<ATLAS_RUNTIME_DIR>/result-processor/` and the recorded path is not written to. |
| The object does not exist in the bucket | `INVALID` evidence with the issue `no k6 metrics file`, as for any missing file. |
| The bucket cannot be read (network, permission, server error) | HTTP 503. The Coordinator retries the call; no evidence is recorded. |
| The run did not succeed | Nothing is fetched. The evidence is `INVALID` and still names the uploaded logs. |
| The reference is not `gs://<configured bucket>/<configured prefix>/…/metrics.json.gz` | Ignored. A reference is never followed outside the harness's own bucket and prefix. |

The bucket identity can create and read objects but cannot overwrite or delete them, so the Processor only reads from the bucket. Its `evidence.json` cache stays on the harness volume.

## Find a run's data

- **Raw files.** `gcloud storage ls gs://atlas-513600-artifacts/campaigns/<campaign>/runs/<run>/` lists the attempt prefixes and their files.
- **Run and evidence through the API.** `GET /api/v1/campaigns/<campaign>/experiments` returns every experiment with its runs and evidence. `GET /api/v1/campaigns/<campaign>/runs/<run_id>` returns one run with its evidence. Both now include the `gs://` references.
- **What planning and analysis read.** `GET /api/v1/campaigns/<campaign>/history`, served from the `experiments` collection in MongoDB.

[cloud-rollout-verification.md](cloud-rollout-verification.md) explains how to reach the API of the deployed stack.

## Verification

From the repository root, with the service dependencies installed:

```sh
export PYTHONPATH=shared/contracts:shared/persistence:src/harness-service:src/agents-service:src/coordinator-service
python -m pytest -c /dev/null -o asyncio_mode=auto --rootdir=. --confcutdir=. \
  tests/contracts src/harness-service/tests/unit src/coordinator-service/tests/unit \
  src/coordinator-service/tests/integration -q
```

Local result on 2026-11-14: **466 passed, 48 skipped**. The same command on `main` before this change gives 430 passed, 47 skipped. The skipped cases need PostgreSQL and MongoDB test databases or a Docker Engine.

| Test file | What it shows |
|---|---|
| `src/harness-service/tests/unit/test_result_retrieval.py` | Every row of the retrieval table above, including recovery from a damaged cache. Processing the raw output of the verified cloud campaign reproduces its recorded result: 100 requests, all HTTP 200, 10 requests per second, p95 0.9701 ms, `VALID`. |
| `src/harness-service/tests/unit/test_k8s_runtime.py` | The run record names the uploaded files after a normal run, a partial upload, a run with no upload and a recovery after a restart. |
| `src/harness-service/tests/unit/test_harness_api.py` | The evidence route fetches from the bucket on the Kubernetes backend, answers 503 when the bucket cannot be read, and never looks for a bucket on the local backend. |
| `tests/contracts/test_execution.py` | `remote_artifacts` is optional, survives a JSON round trip, and unknown fields are still rejected. |
| `src/coordinator-service/tests/integration/test_persistence.py` | A full stubbed campaign: the references reach the campaign record, the experiment documents and the run API, and planning history is unchanged. |

The fixture `src/harness-service/tests/fixtures/cloud_run/metrics.json.gz` is the unmodified raw output of campaign `a3bdc1ca-7d52-4bde-831f-5709f4ec72be`, the campaign recorded in [cloud-rollout-verification.md](cloud-rollout-verification.md).

## Status on the cluster

The verified cloud campaign ran before this change. It shows the upload, the download into the harness, `VALID` evidence, analysis and persisted results. It does not show the `gs://` references in the stored record, or retrieval from the bucket.

Still to do on the cluster:

1. Deploy the harness and the Coordinator from the same commit. The run record gains a field, and the contract rejects fields it does not know, so an old Coordinator would refuse a new harness's record.
2. Run one campaign and capture its experiment document, showing the evidence and the references.
3. Run the database-backed variant of the persistence test against PostgreSQL and MongoDB. It is skipped without `ATLAS_TEST_POSTGRES_URL` and `ATLAS_TEST_MONGO_URL`.

## Limits

- The script is not uploaded. It stays in the harness run folder and, during the run, in the Job's ConfigMap.
- The `evidence.json` cache is local to the harness. After a volume loss the evidence is recomputed from the bucket copy, which gives the same result because processing is deterministic.
- There is no API route that serves a run's files. The references identify them for anyone with access to the bucket.
