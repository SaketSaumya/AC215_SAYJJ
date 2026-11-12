# Request-extraction model: Vertex AI deployment evidence

Captured from the Google Cloud console on 11 November 2026. The same pages are available as one file in [deployment-evidence.pdf](deployment-evidence.pdf).

The Request Understanding extraction model (Qwen2.5-1.5B-Instruct with a merged LoRA adapter) was fine-tuned on Vertex AI custom training, registered in the Vertex AI Model Registry, and deployed to a Vertex AI online prediction endpoint on a GPU node. Each section shows one stage running on Google Cloud. The console now names Vertex AI "Agent Platform"; the API is unchanged.

| Item | Value |
|---|---|
| GCP project / region | `project-4ac7148a-da89-4827-87d` / `us-central1` |
| Training job | Vertex AI custom job `2521717076352040960` (`n1-standard-8`, one NVIDIA T4) |
| Registered model | `atlas-request-extraction` (`3245081575787855872`), version 3 |
| Endpoint | `atlas-request-extraction` (`3528689605056397312`) |
| Deployed model | `386854919895777280`: `n1-standard-4` with one NVIDIA T4, 1 replica, 100% of traffic |
| Serving container | `us-central1-docker.pkg.dev/<project>/atlas-ml/request-extraction` (FastAPI server, Vertex AI prediction contract) |
| Model artifacts | `gs://project-4ac7148a-da89-4827-87d-ml/request-extraction/models/qwen2.5-1.5b-lora-r16-usc1-t4-float32/` |
| Experiment tracking | Weights & Biases project `atlas-request-extraction` ([report](finetuning-report.md)) |

The endpoint was deleted after these captures so the GPU node stops billing. The model stays in the registry, and one command brings the endpoint back:

```bash
cd ml/request-extraction
python -m extraction.submit deploy --model 3245081575787855872@3
```

## 1. Fine-tuning job on Vertex AI custom training

Custom job `2521717076352040960` in `us-central1` finished on `n1-standard-8` with one NVIDIA T4. It ran the project's training image from Artifact Registry. The GPU utilization chart covers the training run.

![Vertex AI custom training job, finished, with its GPU utilization chart](images/gcp-01-training-job.jpg)

## 2. Model Registry entry

`atlas-request-extraction` (model `3245081575787855872`) is registered in the Vertex AI Model Registry. The default version is 3, the deployment status is **Deployed**, and the labels link it to the training run.

![Model Registry list showing atlas-request-extraction, version 3, deployed](images/gcp-02-model-registry.jpg)

## 3. Registered version 3: serving container

Version 3 serves from the project's container (`python -m extraction.serve`). Weights are loaded from the Cloud Storage location shown, and the container exposes the Vertex AI prediction routes `/predict` and `/health`.

![Version 3 details: container image, artifact location, predict and health routes](images/gcp-03-model-version.jpg)

## 4. Online prediction endpoint

Endpoint `3528689605056397312` in `us-central1`. Deployed model `386854919895777280` (version 3) is **Ready** with 100% of traffic, and the chart shows live inference traffic.

![Endpoint page: deployed model ready, 100% traffic split, inferences per second](images/gcp-04-endpoint.jpg)

## 5. Live request from the console's test panel

A request sent from *Deploy & test* to the deployed model. The request carries the current draft and a new user message; the response is the updated load-test request returned by the service.

![Console test panel with the JSON request and the model's JSON response](images/gcp-05-console-test-request.jpg)

## 6. Endpoint traffic and response codes

Requests per second during a 45-request test run against the endpoint. Every response is HTTP 200.

![Endpoint charts: requests per second and response codes, all 200](images/gcp-06-traffic.jpg)

## 7. Endpoint resource usage

One serving replica is running (replica target 1) on the dedicated `n1-standard-4` node with a T4.

![Endpoint resource usage: replica count and target](images/gcp-07-resource-usage.jpg)

## 8. GPU utilization on the serving node

Cloud Monitoring, metric *Vertex AI Endpoint - Accelerator duty cycle* for this endpoint. The T4 reaches 76% utilization while the endpoint answers the test requests, then returns to idle.

![Metrics Explorer: accelerator duty cycle peaking at 76%](images/gcp-08-gpu-utilization.jpg)

## 9. GPU memory on the serving node

Cloud Monitoring, metric *Vertex AI Endpoint - Accelerator memory usage*. GPU memory rises to 6.38 GiB when the serving container loads the model onto the T4 and stays allocated.

![Metrics Explorer: accelerator memory usage at 6.38 GiB](images/gcp-09-gpu-memory.jpg)

## 10. Serving container startup logs

Cloud Logging for the endpoint shows the container starting and then the model loading onto the GPU (`model loaded from gs://... on cuda`). Uvicorn writes its INFO lines to stderr, so Cloud Logging tags them with Error severity.

![Logs Explorer: container start and the model-loaded line](images/gcp-10-startup-logs.jpg)

## 11. Serving request logs

Each `POST /predict` returns 200 OK. Vertex AI health checks call `GET /health`, which also returns 200 OK.

![Logs Explorer: POST /predict and GET /health lines with 200 OK](images/gcp-11-request-logs.jpg)

To read these logs for a running endpoint:

```bash
gcloud logging read 'resource.type="aiplatform.googleapis.com/Endpoint" AND resource.labels.endpoint_id="<endpoint id>"' \
  --project project-4ac7148a-da89-4827-87d --limit 50
```

## 12. Programmatic request with the Vertex AI SDK

The same endpoint called from Python with `aiplatform.Endpoint(...).predict()`. This is a follow-up turn: the client sends the current draft and the new message. The round trip took 8.87 s; it was the first request after the deployment came up.

Request:

```json
{
  "instances": [
    {
      "draft": {
        "target": {"type": "endpoint", "url": "https://catalog.dev.local"},
        "specs": [
          {
            "objective": {"type": "performance_characterization"},
            "slo": {"p95_latency_ms": 400},
            "workload": {"method": "GET", "path": "/api/items", "target_rps": 1000}
          }
        ]
      },
      "questions": [],
      "message": "also keep errors under 2%"
    }
  ]
}
```

Response (the `text` field, which repeats the same JSON as a string, is left out):

```json
{
  "predictions": [
    {
      "spec": {
        "specs": [
          {
            "objective": {"type": "performance_characterization"},
            "slo": {"p95_latency_ms": 400.0, "max_error_rate": 0.02},
            "workload": {"path": "/api/items", "method": "GET", "target_rps": 1000.0}
          }
        ],
        "target": {"type": "endpoint", "url": "https://catalog.dev.local"}
      },
      "valid_json": true
    }
  ],
  "deployed_model_id": "386854919895777280",
  "model_version_id": "3"
}
```

## 13. Endpoint configuration (gcloud)

`gcloud ai endpoints describe 3528689605056397312 --region us-central1`

```yaml
deployedModels:
- createTime: '2026-11-11T19:41:55.281178Z'
  dedicatedResources:
    machineSpec:
      acceleratorCount: 1
      acceleratorType: NVIDIA_TESLA_T4
      machineType: n1-standard-4
  displayName: atlas-request-extraction-v3-t4
  id: '386854919895777280'
  model: projects/711022037819/locations/us-central1/models/3245081575787855872
  modelVersionId: '3'
displayName: atlas-request-extraction
trafficSplit:
  '386854919895777280': 100
```
