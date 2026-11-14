# Milestone 3: fine-tuned request-extraction model

Reports and evidence for the request-extraction fine-tune. The code is in [`ml/request-extraction/`](../../ml/request-extraction/).

| File | Contents |
|---|---|
| [finetuning-report.md](finetuning-report.md) | The Weights & Biases report: task, data, training run, test results against the base model and Gemini, endpoint results and the decision. Includes screenshots of the training run and the report in W&B, and links to both. |
| [pipeline.md](pipeline.md) | The automated Vertex AI pipeline: generate data, train and evaluate, check the test metrics, merge the adapter. Steps, parameters and how to run it. |
| [deployment-evidence.md](deployment-evidence.md) | Console screenshots of the model running on Google Cloud: the Vertex AI training job, the Model Registry entry, the online endpoint, live requests, GPU metrics and logs. |
| [deployment-evidence.pdf](deployment-evidence.pdf) | The same evidence as one PDF. |
| [images/](images/) | The charts and screenshots the two reports use. |
