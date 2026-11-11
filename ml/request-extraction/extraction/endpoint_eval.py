"""Send test-split turns to the deployed Vertex AI endpoint, score the answers and log the run to W&B.

    python -m extraction.endpoint_eval --endpoint <endpoint id> --limit 50

The W&B run (job_type endpoint-test) records the endpoint, the registered model and its deployment,
per-request latency measured from the client, and the same test metrics as the training runs.
"""

import argparse
import statistics
import time
from pathlib import Path

import yaml

from . import evaluate

HERE = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--endpoint", required=True, help="endpoint id or full resource name")
    parser.add_argument("--region")
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--group", default="extraction-v1")
    parser.add_argument("--entity", default="saumya_saket-brown-university")
    parser.add_argument("--project", default="atlas-request-extraction")
    args = parser.parse_args()

    import wandb
    from google.cloud import aiplatform

    g = yaml.safe_load((HERE / "configs" / "gcp.yaml").read_text())
    aiplatform.init(project=g["project"], location=args.region or g["region"])
    endpoint = aiplatform.Endpoint(args.endpoint)
    deployed = endpoint.list_models()[0]
    rows = evaluate.read_jsonl(args.data / "test.jsonl")[:args.limit]

    texts, latencies = [], []
    for i, row in enumerate(rows, 1):
        instance = {"draft": row["draft"], "questions": row["questions"], "message": row["message"]}
        start = time.perf_counter()
        response = endpoint.predict(instances=[instance])
        latencies.append(time.perf_counter() - start)
        texts.append(response.predictions[0]["text"])
        print(f"  {i}/{len(rows)} {latencies[-1]:.2f}s", flush=True)

    run = wandb.init(entity=args.entity, project=args.project, group=args.group, job_type="endpoint-test",
                     name=f"endpoint-{deployed.display_name}", tags=["vertex-endpoint", "online-prediction"],
                     config={"variant": "small-lora-merged-endpoint", "endpoint": endpoint.resource_name,
                             "model": deployed.model, "model_version": deployed.model_version_id,
                             "deployed_model_id": deployed.id,
                             "machine_type": deployed.dedicated_resources.machine_spec.machine_type,
                             "accelerator": str(deployed.dedicated_resources.machine_spec.accelerator_type),
                             "test_examples": len(rows)})
    metrics = evaluate.log_to_wandb(run, rows, texts, sum(latencies))
    ordered = sorted(latencies)
    latency = {"endpoint/latency_p50_s": statistics.median(ordered),
               "endpoint/latency_p95_s": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))],
               "endpoint/latency_max_s": ordered[-1], "endpoint/requests": len(rows)}
    run.summary.update(latency)
    run.log({"endpoint/latency": wandb.Table(columns=["id", "seconds"],
                                             data=[[r["id"], s] for r, s in zip(rows, latencies)])})
    print({k: round(v, 3) for k, v in {**metrics, **latency}.items() if k.startswith(("test/", "endpoint/"))})
    run.finish()


if __name__ == "__main__":
    main()
