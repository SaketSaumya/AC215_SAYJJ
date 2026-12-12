# Request extraction: fine-tuned model

This folder fine-tunes Qwen2.5-1.5B-Instruct with LoRA to do the job of the Request Understanding Agent's extraction step. Given the request draft so far, the questions the service asked and the user's new message, the model returns the updated load-test request as JSON. The production agent uses Gemini; this model is a tracked experiment measured against it. Results and the decision are in the [fine-tuning report](../../docs/ms3/finetuning-report.md).

Everything runs on Vertex AI in project `project-4ac7148a-da89-4827-87d` (`us-central1`) and is tracked in Weights & Biases (project `atlas-request-extraction`).

## Layout

| Path | Contents |
|---|---|
| `extraction/generate.py` | Synthetic dataset: 1,600 train, 200 validation and 250 test turns, with labels exact by construction |
| `extraction/prompts.py` | The two prompts compared: the production prompt (base model and Gemini) and the short prompt the fine-tuned model is trained with; also restores the draft key order at serving time |
| `extraction/scoring.py` | Valid JSON, exact match, field F1, invented-field rate, campaign count |
| `extraction/train.py` | LoRA training with TRL, then scoring of the base and the fine-tuned model on the test split, logged to W&B |
| `extraction/evaluate.py` | Scoring helpers and W&B logging shared by the evaluation scripts |
| `extraction/eval_gemini.py` | The Gemini baseline with the production prompt |
| `extraction/merge.py` | Merges the adapter into the base weights |
| `extraction/submit.py` | Builds the image and starts the Vertex AI jobs: train, merge, register, deploy, undeploy |
| `extraction/pipeline.py` | The same workflow as one Vertex AI pipeline; compiled to `pipeline.yaml` |
| `extraction/serve.py` | Prediction server in the Vertex AI custom-container contract (`POST /predict`, `GET /health`) |
| `extraction/endpoint_eval.py` | Scores a deployed endpoint on the test split and logs the results to W&B |
| `extraction/report.py` | Publishes the W&B report and draws the charts in `docs/ms3/images/` |
| `configs/qwen2.5-1.5b-lora.yaml` | Training run: model, LoRA settings, schedule, evaluation and W&B project |
| `configs/smoke-cpu.yaml` | A few steps on CPU, to check the code path before a GPU job |
| `configs/gcp.yaml` | Project, region, bucket, registry, service account, and the machines for training, the pipeline and serving |
| `scripts/setup_gcp.sh` | One-time setup: APIs, bucket, Artifact Registry, the `atlas-trainer` service account and its roles, the W&B key in Secret Manager |
| `Dockerfile` | One image for training, merging and serving |
| `tests/` | Scoring, dataset, prompt, pipeline and prediction-server tests; no GPU or weights needed |

## Setup

```bash
cd ml/request-extraction
python -m venv .venv
.venv/bin/pip install -r requirements-train.txt -r requirements-serve.txt google-cloud-aiplatform kfp pytest httpx
bash scripts/setup_gcp.sh      # once per project; reads WANDB_API_KEY from ../../../secrets/atlas.env and never prints it
```

`setup_gcp.sh` is safe to run again. To use another project, run it with `PROJECT=<id>` and change `configs/gcp.yaml` to match.

## Train

```bash
.venv/bin/python -m extraction.generate --out data --seed 7
.venv/bin/python -m extraction.submit build              # Cloud Build; the image tag is the commit plus the build time
.venv/bin/python -m extraction.submit upload-data
.venv/bin/python -m extraction.submit train --config configs/qwen2.5-1.5b-lora.yaml --machine t4
```

The job runs as `atlas-trainer`, reads the W&B key from Secret Manager, and logs two runs: the base model scored on the test split, and the fine-tuning run with its test scores. The logged run is [`4v8n6qs1`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/4v8n6qs1).

Baseline: `.venv/bin/python -m extraction.eval_gemini --data data` (needs `GEMINI_API_KEY`).

## Pipeline

```bash
.venv/bin/python -m extraction.pipeline compile           # writes pipeline.yaml
.venv/bin/python -m extraction.pipeline run               # submits a run to Vertex AI Pipelines
```

Steps, parameters and the metric limits are described in [docs/ms3/pipeline.md](../../docs/ms3/pipeline.md).

## Register, deploy and serve

```bash
.venv/bin/python -m extraction.submit merge --run qwen2.5-1.5b-lora-r16-usc1-t4
.venv/bin/python -m extraction.submit register --run qwen2.5-1.5b-lora-r16-usc1-t4
.venv/bin/python -m extraction.submit deploy --model <model id>@<version>      # n1-standard-4 with one T4
.venv/bin/python -m extraction.endpoint_eval --endpoint <endpoint id>
.venv/bin/python -m extraction.submit undeploy --endpoint <endpoint id>
```

The endpoint bills for its GPU node while it is deployed, so it is removed after use. The model stays in the registry. The request and response formats are in [docs/ms3/api.md](../../docs/ms3/api.md#2-request-extraction-prediction-api); console evidence is in [docs/ms3/deployment-evidence.md](../../docs/ms3/deployment-evidence.md).

## Tests

```bash
.venv/bin/python -m pytest -q tests
```

## MS5 automation

See [automatic retraining and gated release](../../docs/ms5/ml-release.md). The source pipeline now snapshots and validates supplied or generated data. The checked-in `pipeline.yaml` is historical MS3 evidence; the automated release compiles a fresh spec from `extraction/pipeline.py` for its newly built image and archives it.
