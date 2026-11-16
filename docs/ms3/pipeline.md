# Request-extraction pipeline

The fine-tuning workflow as one Vertex AI (Agent Platform) pipeline. It runs the steps that were first run by hand, in order, and stops before the merge when the test metrics are outside their limits.

- **Definition:** [`ml/request-extraction/extraction/pipeline.py`](../../ml/request-extraction/extraction/pipeline.py) (Kubeflow Pipelines SDK v2)
- **Compiled spec:** [`ml/request-extraction/pipeline.yaml`](../../ml/request-extraction/pipeline.yaml)
- **Status:** run on Vertex AI Pipelines. Run [`atlas-request-extraction-20261115185456`](https://console.cloud.google.com/vertex-ai/locations/us-central1/pipelines/runs/atlas-request-extraction-20261115185456?project=project-4ac7148a-da89-4827-87d) succeeded on 2026-11-15 ([recorded run](#recorded-run)). The results in [finetuning-report.md](finetuning-report.md) come from the same modules run earlier as separate Vertex AI jobs.

## Steps

```mermaid
flowchart LR
    A[Generate dataset] --> B[Train and evaluate<br/>one T4 GPU]
    B --> C{Check test metrics}
    C -- pass --> D[Merge adapter<br/>into base model]
    C -- fail --> E([Stop: no merged model])
```

| Step | Runs | Reads | Writes |
|---|---|---|---|
| Generate dataset | `python -m extraction.generate` | The seed | `data/<data_version>/{train,val,test}.jsonl` |
| Train and evaluate | `python -m extraction.train` on one NVIDIA T4 | The dataset, `configs/qwen2.5-1.5b-lora.yaml` | `runs/<run_name>/adapter/`, `runs/<run_name>/metrics.json`, two W&B runs (base model and fine-tuned) |
| Check test metrics | A small Python step | `metrics.json` | `pass` or `fail` |
| Merge adapter | `python -m extraction.merge`, only on `pass` | The adapter | `models/<run_name>-<dtype>/`, ready for `extraction.submit register` |

All paths are under `gs://<bucket>/request-extraction/`. The first, second and fourth steps run the project image from Artifact Registry, the same one the manual jobs use. Registering and deploying the merged model stay manual (`extraction.submit register`, `deploy`), because a deployment starts a billed GPU node.

## Recorded run

Run [`atlas-request-extraction-20261115185456`](https://console.cloud.google.com/vertex-ai/locations/us-central1/pipelines/runs/atlas-request-extraction-20261115185456?project=project-4ac7148a-da89-4827-87d) in `us-central1`, submitted with `python -m extraction.pipeline run` and the default parameters. It ran as the `atlas-trainer` service account on the image tagged `fbe20ea-dirty-202611111552`.

| Step | State | Duration |
|---|---|---|
| Generate dataset | Succeeded | about 7 min |
| Train and evaluate | Succeeded | about 65 min, including scoring the base model and the fine-tuned model |
| Check test metrics | Succeeded: `pass` | about 3 min |
| Merge adapter into base model | Succeeded | about 5 min |

The whole run took 1 h 21 min. The merged model (5.8 GB, float32) is at `gs://<bucket>/request-extraction/models/qwen2.5-1.5b-lora-r16-pipeline-float32/`.

Test metrics on the 250 test turns, against the training job in the report:

| Metric | Pipeline run, W&B [`155h93g2`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/155h93g2) | Training job, W&B [`4v8n6qs1`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/4v8n6qs1) | Limit |
|---|---|---|---|
| Valid JSON | 1.000 | 1.000 | at least 0.99 |
| Exact match | 0.868 | 0.852 | |
| Field F1 | 0.983 | 0.984 | at least 0.95 |
| Invented-field rate | 0.092 | 0.088 | at most 0.15 |
| Campaign count | 0.988 | 0.992 | |

The base model scored in the same run is W&B run [`lau3kta7`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/lau3kta7). The pipeline reproduces the separately run training job within a few test turns, so the decision in the report stands.

## Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `run_name` | `qwen2.5-1.5b-lora-r16-pipeline` | Folder under `runs/` and the W&B run name |
| `data_version` | `v1` | Folder under `data/` |
| `data_seed` | `7` | Seed of the dataset generator |
| `dtype` | `float32` | Precision of the merged weights |
| `min_valid_json_rate` | `0.99` | The merge is skipped below this |
| `min_field_f1` | `0.95` | The merge is skipped below this |
| `max_invented_field_rate` | `0.15` | The merge is skipped above this |

The three limits stop a failed or degraded training run from producing a merged model. They are not the rule for replacing Gemini in production, which is in the [report's decision section](finetuning-report.md#decision). The logged fine-tuned run (1.000, 0.984, 0.088) passes them; the base model (0.972, 0.642, 0.748) does not.

## Run it

From `ml/request-extraction/`, after `bash scripts/setup_gcp.sh` and `python -m extraction.submit build`:

```bash
pip install kfp
python -m extraction.pipeline compile     # writes pipeline.yaml and starts nothing
python -m extraction.pipeline run         # compiles and submits one run
python -m extraction.pipeline run --param run_name=my-run --param min_field_f1=0.97
```

`run` prints the pipeline job's resource name; the run then appears under *Pipelines* in the Vertex AI console, with one node per step. The compiled `pipeline.yaml` can also be started from the console with *Create run*.

Project, region, bucket and the machine size of each step come from `configs/gcp.yaml`. The steps run as the `atlas-trainer` service account, which reads the W&B key from Secret Manager. `scripts/setup_gcp.sh` grants that account the Vertex AI User role that pipeline runs need. A run submitted in the first minutes after the role is granted can fail with `aiplatform.metadataStores.get` denied; resubmitting once the role has propagated works.

## Checks without a run

```bash
python -m pytest -q tests                 # includes a test that compiles the pipeline and checks its structure
```

The test confirms the order of the steps, that the merge sits behind the metric check, that the training step requests one GPU, and that every step uses the image tag the pipeline was compiled for.
