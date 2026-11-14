# Request extraction: LoRA fine-tune of Qwen2.5-1.5B against the Gemini baseline

This is the repository copy of the Weights & Biases report for the request-extraction fine-tune.

- **W&B report:** [Request extraction: LoRA fine-tune of Qwen2.5-1.5B against the Gemini baseline](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/reports/Request-extraction-LoRA-fine-tune-of-Qwen2-5-1-5B-against-the-Gemini-baseline--VmlldzoxODI5NTU0NA?accessToken=z8x4o6ks3yioalo83mec8u25oqz07js3cvp5n1x1xpvxk4fzt7wk1iw0bbcrdk9n). This is a view-only link: it opens the report and its live charts without a W&B account.
- **W&B project:** [saumya_saket-brown-university/atlas-request-extraction](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction). The project and its run pages, linked by run ID below, are visible to team members only; the screenshots on this page show them.
- **Code:** [`ml/request-extraction/`](../../ml/request-extraction/)

The report text and every number below come from the runs logged in that project. `python -m extraction.report publish` writes the W&B report and `python -m extraction.report figures` draws the charts on this page from the same runs.

## Summary

ATLAS turns a user's description of a load test into a request JSON: a target, one or more campaign specs and a budget. Production uses Gemini 3.1 Flash-Lite with a long prompt. This experiment asks whether a 1.5B-parameter open model, fine-tuned with LoRA, can do the same extraction.

| Model | W&B run | Valid JSON | Exact match | Field F1 | Invented-field rate | Campaign count |
|---|---|---|---|---|---|---|
| Gemini 3.1 Flash-Lite, production prompt (all 250 turns) | [`217uky6n`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/217uky6n) | 0.964 | 0.936 | 0.981 | 0.028 | 0.964 |
| Gemini 3.1 Flash-Lite, the 241 turns the API answered | same run, `answered/` metrics | 1.000 | 0.971 | 0.998 | 0.029 | 1.000 |
| Qwen2.5-1.5B-Instruct, base, production prompt | [`ov9v5mde`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/ov9v5mde) | 0.972 | 0.132 | 0.642 | 0.748 | 0.864 |
| Qwen2.5-1.5B-Instruct + LoRA, scored in the training job | [`4v8n6qs1`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/4v8n6qs1) | 1.000 | 0.852 | 0.984 | 0.088 | 0.992 |
| The same model served from a Vertex AI endpoint | [`2idmq58h`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/2idmq58h) | 1.000 | 0.852 | 0.984 | 0.088 | 0.992 |

Fine-tuning takes the small model from 13% to 85% exact matches and from 0.64 to 0.98 field F1. It does not reach Gemini: it adds a value the user never stated in 8.8% of turns, against under 3% for Gemini. Under the rule fixed before training, Gemini stays in production and this model remains a tracked experiment.

![Exact match rate, field F1 and invented-field rate for the four models](images/model-comparison.png)

## Task, data and metrics

**Input.** The request draft so far, the follow-up questions the service asked, and the user's new message. **Output.** The updated request JSON.

**Data.** 2,050 synthetic conversation turns: 1,600 train, 200 validation, 250 test (`extraction/generate.py`, seed 7). Each example samples the facts first and then writes a message that states them, so the label is exact by construction and no model wrote it. Train and validation use one family of phrasings; the test split uses a second family that training never sees.

**Metrics** (`extraction/scoring.py`). Each JSON is flattened into leaves such as `target.port`.

| Metric | Meaning |
|---|---|
| Valid JSON | The output parses as one JSON object |
| Exact match | Every leaf equals the label |
| Field F1 | Precision and recall over leaves |
| Invented-field rate | Share of turns where the output holds a leaf the label does not |
| Campaign count | The number of specs is right |

## Training run

One Vertex AI (Agent Platform) custom job, [`2521717076352040960`](deployment-evidence.md#1-fine-tuning-job-on-vertex-ai-custom-training), on one NVIDIA T4 in `us-central1`, logged as W&B run [`4v8n6qs1`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/4v8n6qs1).

| Setting | Value |
|---|---|
| Base model | `Qwen/Qwen2.5-1.5B-Instruct` |
| Adapter | LoRA, rank 16, alpha 32, dropout 0.05, all linear layers |
| Schedule | 3 epochs, 300 steps, learning rate 2e-4, 20 warm-up steps |
| Batch | 8 with gradient accumulation 2 (effective 16), max length 1,024 tokens |
| Precision | fp32 weights with fp16 mixed precision |
| Seed | 7 |
| Hardware | `n1-standard-8` with one NVIDIA T4 |
| Training time | 20.8 minutes |

Validation loss falls from 0.011 at step 50 to 0.0017 at step 300 and keeps falling with the training loss. The test split in the next section uses phrasings the training data never contains.

![Training and validation loss and token accuracy by training step](images/training-curves.png)

### The run in W&B

The training metrics of run `4v8n6qs1` as W&B shows them:

![W&B run page: training loss, token accuracy, learning rate and gradient norm charts](images/wandb-01-training-run-charts.jpg)

The run overview records the command, the Vertex AI worker host, the Tesla T4 and the full configuration. The `vertex-l4` tag comes from the config file's default tags; the job ran on a T4, as the hardware block shows.

![W&B run overview: state, runtime, command, hardware and config](images/wandb-02-training-run-overview.jpg)

Every job in the experiment is a run in the same project, including the retries that failed or were stopped:

![W&B project run table with the training, evaluation, baseline and endpoint-test runs](images/wandb-03-project-runs.jpg)

## Results on the test split

All four runs score the same 250 test turns. The base model and Gemini receive the production prompt; the fine-tuned model receives a short prompt, because the task description is in its weights. Gemini's first row counts 9 requests the free-tier API did not answer as misses; the `answered/` metrics on its run leave those out.

Exact match by scenario, base against fine-tuned:

![Exact match rate by scenario for the base and fine-tuned model](images/scenario-exact-match.png)

The fine-tuned model is weakest on `constraints` (0.35 exact match, 0.95 field F1). Most of those misses concern the overall budget: in 9 of the 26 turns it adds a `total_budget_usd` the user never gave, and in 4 it drops one that was stated. Follow-up answers and bottleneck requests are all correct.

## Serving from a Vertex AI endpoint

The adapter was merged into the base weights, registered in the Vertex AI Model Registry and deployed to an endpoint on one T4 (`extraction.submit merge`, `register`, `deploy`). `extraction.endpoint_eval` sends the 250 test turns to the endpoint one at a time. The console evidence is in [deployment-evidence.md](deployment-evidence.md).

| Endpoint version | W&B run | Turns | Exact match | Field F1 | Latency p50 | Latency p95 |
|---|---|---|---|---|---|---|
| 1 | [`uemfxao7`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/uemfxao7) | 50 | 0.380 | 0.886 | 3.6 s | 7.7 s |
| 2 | [`7l6y2y5m`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/7l6y2y5m) | 250 | 0.400 | 0.874 | 3.5 s | 6.4 s |
| 3, key order restored | [`2idmq58h`](https://forge.coreweave.com/wandb/saumya_saket-brown-university/atlas-request-extraction/runs/2idmq58h) | 250 | 0.852 | 0.984 | 3.6 s | 6.5 s |

Versions 1 and 2 scored far below the training job. The cause was not the model: Vertex AI delivers each prediction instance with its JSON keys sorted, so the draft reached the model in an order it was never trained on. Version 3 restores the training order in the serving container (`prompts.in_training_order`) and reproduces the training-job scores exactly.

![Exact match by endpoint version, and latency of version 3](images/endpoint-versions.png)

## Decision

The rule written down before training: switch to the fine-tuned model only if its field F1 is at least Gemini's, its invented-field rate is no higher than Gemini's, it reaches a resolved request at least as often as Gemini, and serving it fits the cost limits.

| Check | Fine-tuned | Gemini | Holds |
|---|---|---|---|
| Field F1 | 0.984 | 0.998 on answered turns (0.981 with unanswered calls as misses) | No |
| Invented-field rate | 0.088 | 0.029 | No |
| Resolved requests in the service | Not measured: the model is not connected to the service | | - |
| Serving cost | One always-on T4 node, about $0.55 per hour | Free tier | No |

**Decision.** Gemini remains the production extractor. The fine-tuned model is not connected to the services. Its adapter, merged weights and serving image stay in the bucket and the Model Registry, and the endpoint is removed when not in use.

**What would change the result.** Train with shuffled draft key orders so the model no longer depends on one order, and add drafts that already contain constraints, which the training data lacks.

## The report in W&B

Screenshots of the published W&B report, whose charts are live panels over the runs above.

![W&B report: title and summary table](images/wandb-04-report-summary.jpg)

![W&B report: training run panels](images/wandb-05-report-training.jpg)

![W&B report: test results for the four models](images/wandb-06-report-results.jpg)

![W&B report: exact match by scenario](images/wandb-07-report-scenarios.jpg)

![W&B report: endpoint versions and latency](images/wandb-08-report-endpoint.jpg)

## Reproduce

From `ml/request-extraction/`, with the project and region set in `configs/gcp.yaml` and `WANDB_API_KEY` stored in Secret Manager by `scripts/setup_gcp.sh`:

```bash
python -m extraction.generate --out data --seed 7             # the dataset
python -m extraction.submit build                             # training and serving image
python -m extraction.submit upload-data
python -m extraction.submit train --config configs/qwen2.5-1.5b-lora.yaml --machine t4
python -m extraction.eval_gemini --data data                  # Gemini baseline, needs GEMINI_API_KEY
python -m extraction.submit merge --run qwen2.5-1.5b-lora-r16-usc1-t4
python -m extraction.submit register --run qwen2.5-1.5b-lora-r16-usc1-t4
python -m extraction.submit deploy --model <model id>@<version>
python -m extraction.endpoint_eval --endpoint <endpoint id>   # scores the endpoint, logs to W&B
python -m extraction.submit undeploy --endpoint <endpoint id>
python -m extraction.report publish                           # this report in W&B
python -m extraction.report figures --out ../../docs/ms3/images
```
