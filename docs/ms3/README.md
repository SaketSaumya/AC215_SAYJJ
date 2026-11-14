# Milestone 3 documents

Documents and evidence for Milestone 3, grouped by objective. The [main README](../../README.md#milestone-3) covers the changes since Milestone 2 and how to reproduce, deploy, run and call everything.

## Training and experiment tracking

| File | Contents |
|---|---|
| [finetuning-report.md](finetuning-report.md) | The Weights & Biases report: task, data, the Vertex AI training run, test results against the base model and Gemini, endpoint results and the decision. Includes W&B screenshots of the training run, the project and the published report, and how to reproduce the run. |

## ML workflow

| File | Contents |
|---|---|
| [pipeline.md](pipeline.md) | The Vertex AI pipeline: generate data, train and evaluate, check the test metrics, merge the adapter. Steps, parameters and how to run it. |

## Deployment

| File | Contents |
|---|---|
| [deployment-evidence.md](deployment-evidence.md) | The fine-tuned model on Vertex AI: training job, Model Registry, online endpoint, live requests, GPU metrics and logs, with console screenshots. Also as one PDF: [deployment-evidence.pdf](deployment-evidence.pdf). |
| [cloud-rollout-verification.md](cloud-rollout-verification.md) | The four ATLAS services on GKE: the rollout configuration and a campaign run end to end on the cluster. |
| [kubernetes-provisioning.md](kubernetes-provisioning.md) | How the Harness deploys the service under test on Kubernetes: design, configuration and verification. |
| [vertex-ai.md](vertex-ai.md) | The agents' Gemini calls through Vertex AI with Workload Identity. |
| [metrics-and-results.md](metrics-and-results.md) | Where a run's raw k6 output, run record and evidence are stored, how the Result Processor retrieves raw metrics from Cloud Storage, and how to find a run's data. |

## API

| File | Contents |
|---|---|
| [api.md](api.md) | The ATLAS REST API and the request-extraction prediction API: endpoints, input and output formats, example calls and tests. |

## Monitoring

| File | Contents |
|---|---|
| [logging.md](logging.md) | What is monitored in Cloud Logging, how to query each service, the log-collection check and the verified run. |

## Evidence

| Folder | Contents |
|---|---|
| [images/](images/) | Screenshots and charts: `wandb-*` (W&B run and report), `gcp-*` (Vertex AI console, Cloud Monitoring, Cloud Logging) and the result charts. |
| [evidence/](evidence/) | Captured output of the GKE verification: the campaign request, record, events, report, Cloud Storage paths, image digests, and the Cloud Logging samples. |
