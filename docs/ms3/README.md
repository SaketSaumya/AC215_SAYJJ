# Milestone 3 documents

## Fine-tuned request-extraction model

The code is in [`ml/request-extraction/`](../../ml/request-extraction/).

| File | Contents |
|---|---|
| [finetuning-report.md](finetuning-report.md) | The Weights & Biases report: task, data, training run, test results against the base model and Gemini, endpoint results and the decision. Includes screenshots of the training run and the report in W&B, and links to both. |
| [pipeline.md](pipeline.md) | The automated Vertex AI pipeline: generate data, train and evaluate, check the test metrics, merge the adapter. Steps, parameters and how to run it. |
| [deployment-evidence.md](deployment-evidence.md) | Console screenshots of the model running on Google Cloud: the Vertex AI training job, the Model Registry entry, the online endpoint, live requests, GPU metrics and logs. |
| [deployment-evidence.pdf](deployment-evidence.pdf) | The same evidence as one PDF. |
| [images/](images/) | The charts and screenshots the reports above use. |

## ATLAS on GKE

| File | Contents |
|---|---|
| [kubernetes-provisioning.md](kubernetes-provisioning.md) | Provisioning the service under test on Kubernetes: design, configuration and verification. |
| [remi-pr9-review.md](remi-pr9-review.md) | Review record of the Kubernetes k6 Executor. |
| [metrics-and-results.md](metrics-and-results.md) | Where a run's raw k6 output, run record and evidence are stored, how the Result Processor retrieves raw metrics from GCS, and how to find a run's data. |
| [vertex-ai.md](vertex-ai.md) | Agent model calls through Vertex AI. |
| [logging.md](logging.md) | Cloud Logging for the deployed services. |
| [cloud-rollout-verification.md](cloud-rollout-verification.md) | The rollout configuration and the campaign verified end to end on the cluster. |
| [evidence/](evidence/) | Captured output of that verification and of the logging check. |
