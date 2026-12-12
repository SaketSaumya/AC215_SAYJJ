"""Main-only automation: prepare/train/evaluate, enforce metrics, then promote a model.

Requires an explicitly configured Vertex endpoint and separate ML deployment identity.
Never undeploys the serving model to make room for a candidate. Requires spare quota.
"""

import argparse
import json
import math
import os
import time
from pathlib import Path

from . import pipeline, submit

LIMITS = {"test/valid_json_rate": (0.99, 1.0), "test/field_f1": (0.95, 1.0),
          "test/invented_field_rate": (0.0, 0.15)}


def validate_metrics(metrics):
    for name, (low, high) in LIMITS.items():
        value = metrics.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"Missing or invalid metric: {name}")
        if not low <= value <= high:
            raise ValueError(f"Model rejected: {name}={value} outside [{low}, {high}]")


def wait_pipeline(job, timeout=10800):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = job.state.name
        if state == "PIPELINE_STATE_SUCCEEDED":
            return
        if state in {"PIPELINE_STATE_FAILED", "PIPELINE_STATE_CANCELLED", "PIPELINE_STATE_PAUSED"}:
            raise RuntimeError(f"Training pipeline ended in {state}")
        time.sleep(30)
    job.cancel()
    raise TimeoutError("Training deadline exceeded; cancellation requested")


def promote(model, endpoint, machine, output, instance):
    previous = dict(endpoint.traffic_split)
    old_ids = {m.id for m in endpoint.list_models()}
    if old_ids and (sum(previous.values()) != 100 or len([v for v in previous.values() if v]) != 1):
        raise ValueError("Existing custom traffic split requires operator coordination")
    recovery = {"endpoint": endpoint.resource_name, "previous_traffic": previous,
                "previous_deployments": sorted(old_ids), "candidate_model": model.resource_name}
    (output / "model-recovery.json").write_text(json.dumps(recovery, indent=2) + "\n")
    deploy_completed = False
    try:
        model.deploy(endpoint=endpoint, deployed_model_display_name="atlas-ct-candidate",
                     machine_type=machine["machine_type"], accelerator_type=machine.get("accelerator_type"),
                     accelerator_count=machine.get("accelerator_count") or None,
                     min_replica_count=1, max_replica_count=1, traffic_percentage=100,
                     deploy_request_timeout=3600)
        deploy_completed = True
        candidates = [m.id for m in endpoint.list_models() if m.id not in old_ids]
        if len(candidates) != 1:
            raise RuntimeError("Cannot identify exactly one deployed candidate")
        candidate = candidates[0]
        response = endpoint.predict(instances=[instance], timeout=120)
        if (response.deployed_model_id != candidate or not response.predictions
                or response.predictions[0].get("valid_json") is not True):
            raise RuntimeError("Candidate serving verification failed")
    except BaseException:
        (output / "model-outcome.txt").write_text("rollback_failed\n")
        # Reconcile even when deploy returned an ambiguous timeout; do not resubmit it.
        if previous:
            endpoint.update(traffic_split=previous)
            if dict(endpoint.traffic_split) != previous:
                raise RuntimeError("Model traffic restoration could not be verified")
        new_ids = [deployed.id for deployed in endpoint.list_models() if deployed.id not in old_ids]
        for deployed_id in new_ids:
            endpoint.undeploy(deployed_id)
        if not deploy_completed and not new_ids:
            raise RuntimeError("Deployment completion is unknown; inspect Vertex operations before retrying")
        (output / "model-outcome.txt").write_text("failed_but_recovered\n")
        raise
    (output / "model-outcome.txt").write_text("promoted_cleanup_pending\n")
    # Keep the previous model available through verification; remove it only after success.
    for old_id in old_ids:
        endpoint.undeploy(old_id)
    (output / "model-outcome.txt").write_text("promoted\n")
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-uri", default="",
                        help="GCS directory with train/val/test JSONL; blank generates data")
    args = parser.parse_args()
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Automated ML releases require main")
    run_id, attempt = os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]
    if not run_id.isdigit() or not attempt.isdigit():
        raise SystemExit("Invalid workflow run identity")
    if args.source_uri and not args.source_uri.startswith("gs://"):
        raise SystemExit("source-uri must be a GCS directory")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "model-outcome.txt").write_text("incomplete\n")
    from google.cloud import aiplatform, storage

    g = submit.gcp()
    endpoint_name = f"projects/{g['project']}/locations/{g['region']}/endpoints/"
    if not args.endpoint.startswith(endpoint_name) or not args.endpoint.removeprefix(endpoint_name).isdigit():
        raise SystemExit("Endpoint must be a full resource name in the configured ML project/region")
    aiplatform.init(project=g["project"], location=g["region"])
    endpoint = aiplatform.Endpoint(args.endpoint)
    endpoint.list_models()  # Fail access/setup errors before paying for a build or GPU run.
    run_name = f"ct-{run_id}-{attempt}"
    submit.build(g)
    tag = submit.LAST_IMAGE.read_text().strip()
    spec = pipeline.compile_spec(g, tag, args.output / "pipeline.yaml")
    job = pipeline.job(g, spec, {"run_name": run_name, "data_version": run_name, "source_uri": args.source_uri})
    job.submit(service_account=f"{g['service_account']}@{g['project']}.iam.gserviceaccount.com")
    (args.output / "release.json").write_text(json.dumps({
        "commit": os.environ["GITHUB_SHA"], "pipeline": job.resource_name, "image": submit.image_uri(g, tag),
        "run": run_name, "source_uri": args.source_uri, "thresholds": LIMITS,
    }, indent=2) + "\n")
    try:
        wait_pipeline(job)
    except BaseException:
        if job.state.name not in {"PIPELINE_STATE_SUCCEEDED", "PIPELINE_STATE_FAILED", "PIPELINE_STATE_CANCELLED"}:
            job.cancel()
        raise
    bucket = storage.Client(project=g["project"]).bucket(g["bucket"])
    metrics = json.loads(bucket.blob(f"request-extraction/runs/{run_name}/metrics.json").download_as_text())
    (args.output / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    validate_metrics(metrics)  # Fail closed even if the pipeline finished with its merge branch skipped.
    manifest = bucket.blob(f"request-extraction/data/{run_name}/manifest.json").download_as_text()
    (args.output / "dataset-manifest.json").write_text(manifest)
    sample = json.loads(bucket.blob(f"request-extraction/data/{run_name}/test.jsonl")
                        .download_as_text().splitlines()[0])
    model = aiplatform.Model.upload(
        display_name=run_name, artifact_uri=f"gs://{g['bucket']}/request-extraction/models/{run_name}-float32/",
        serving_container_image_uri=submit.image_uri(g, tag),
        serving_container_command=["python", "-m", "extraction.serve"], serving_container_ports=[8080],
        serving_container_predict_route="/predict", serving_container_health_route="/health",
        labels={"app": "atlas", "release": run_name})
    promote(model, endpoint, g["serving"]["t4"], args.output,
            {key: sample[key] for key in ("draft", "questions", "message")})


if __name__ == "__main__":
    main()
