"""Build the training image, upload the data and start the Vertex AI (Agent Platform) custom job.

    python -m extraction.submit build
    python -m extraction.submit upload-data
    python -m extraction.submit train --config configs/qwen2.5-1.5b-lora.yaml [--machine t4|cpu]
    python -m extraction.submit merge --run qwen2.5-1.5b-lora-r16-usc1-t4
    python -m extraction.submit register --run qwen2.5-1.5b-lora-r16-usc1-t4
    python -m extraction.submit deploy --model <model id>[@version] [--machine t4|cpu] [--endpoint <id>]
    python -m extraction.submit undeploy --endpoint <endpoint id>

Project, region, bucket and registry come from configs/gcp.yaml.
"""

import argparse
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parents[1]  # ml/request-extraction
PROMPT = HERE.parents[1] / "src" / "agents-service" / "atlas_agents" / "request_understanding" / "prompts" / "extract.md"


def gcp() -> dict:
    return yaml.safe_load((HERE / "configs" / "gcp.yaml").read_text())


LAST_IMAGE = HERE / "outputs" / "last_image_tag.txt"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, check=True).stdout.strip()


def source_version() -> str:
    """Commit, marked dirty if this folder has uncommitted changes, plus build time: one tag per build."""
    dirty = "-dirty" if _git("status", "--porcelain", "--", ".") else ""
    return f"{_git('rev-parse', '--short', 'HEAD')}{dirty}-{datetime.now(timezone.utc):%Y%m%d%H%M}"


def image_uri(g: dict, tag: str) -> str:
    return f"{g['region']}-docker.pkg.dev/{g['project']}/{g['repository']}/{g['image']}:{tag}"


def build(g: dict) -> None:
    """Cloud Build builds for linux/amd64, whatever the laptop is."""
    tag = source_version()
    with tempfile.TemporaryDirectory() as tmp:
        context = Path(tmp)
        for name in ("Dockerfile", "requirements-train.txt", "requirements-serve.txt"):
            shutil.copy(HERE / name, context / name)
        for name in ("extraction", "configs"):
            shutil.copytree(HERE / name, context / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(PROMPT, context / "extraction" / "extract.md")  # the production prompt, for the baseline
        (context / "cloudbuild.yaml").write_text(yaml.safe_dump({
            "steps": [{"name": "gcr.io/cloud-builders/docker",
                       "args": ["build", "--build-arg", f"GIT_COMMIT={tag}",
                                "-t", image_uri(g, tag), "-t", image_uri(g, "latest"), "."]},
                      # Fail the build, not the GPU job, if the package cannot load inside the image.
                      {"name": "gcr.io/cloud-builders/docker",
                       "args": ["run", "--rm", "--entrypoint", "python", image_uri(g, tag), "-c",
                                "import shutil, torch, extraction.train, extraction.merge, extraction.serve, "
                                "extraction.prompts as p; p._template(); "
                                "assert shutil.which('gcc'), 'no C compiler for triton'; "
                                "assert torch.version.cuda.startswith('12.'), torch.version.cuda; "
                                "print('torch', torch.__version__)"]}],
            "images": [image_uri(g, tag), image_uri(g, "latest")],
            "options": {"machineType": "E2_HIGHCPU_8"},
            "timeout": "3600s",
        }))
        subprocess.run(["gcloud", "builds", "submit", str(context), "--project", g["project"],
                        "--region", g["region"], "--config", str(context / "cloudbuild.yaml")], check=True)
    LAST_IMAGE.parent.mkdir(exist_ok=True)
    LAST_IMAGE.write_text(tag)
    print(f"pushed {image_uri(g, tag)}")


def upload_data(g: dict) -> None:
    destination = f"gs://{g['bucket']}/request-extraction/data/{g['data_version']}/"
    files = [str(HERE / "data" / f"{s}.jsonl") for s in ("train", "val", "test")]
    subprocess.run(["gcloud", "storage", "cp", *files, destination, "--project", g["project"]], check=True)
    print(f"uploaded to {destination}")


def train(g: dict, config: Path, machine: str, overrides: list[str], tag: str | None,
          wait_hours: float | None, region: str | None) -> None:
    from google.cloud import aiplatform
    from google.cloud.aiplatform_v1.types import custom_job

    if tag is None:
        if not LAST_IMAGE.is_file():
            raise SystemExit("no image built yet: run `python -m extraction.submit build` or pass --tag")
        tag = LAST_IMAGE.read_text().strip()
    run_name = yaml.safe_load(config.read_text())["run_name"]
    for item in overrides:
        if item.startswith("run_name="):
            run_name = item.partition("=")[2]
    args = ["--config", f"configs/{config.name}"]
    for item in overrides:
        args += ["--set", item]
    if machine == "cpu":
        args += ["--set", "require_gpu=false", "--set", "train.bf16=false"]
    if machine == "t4":  # 16 GB and no bf16
        args += ["--set", "train.bf16=false", "--set", "train.fp16=true", "--set", "eval.batch_size=8"]
    spec = {
        "machine_spec": g["machine"][machine],
        "replica_count": 1,
        "container_spec": {
            "image_uri": image_uri(g, tag),
            "args": args,
            "env": [{"name": "WANDB_API_KEY_SECRET",
                     "value": f"projects/{g['project']}/secrets/{g['wandb_secret']}/versions/latest"}],
        },
    }
    # The job may run in another region when GPUs are short; it still pulls the image and reads the
    # data from the home region.
    aiplatform.init(project=g["project"], location=region or g["region"],
                    staging_bucket=f"gs://{g['bucket']}/request-extraction/staging")
    job = aiplatform.CustomJob(display_name=f"{run_name}-{machine}", worker_pool_specs=[spec],
                               labels={"app": "atlas", "experiment": "request-extraction"})
    # Flex start (Dynamic Workload Scheduler) queues the job until a GPU frees up instead of failing
    # on a regional stockout; it waits at most wait_hours.
    scheduling = {} if wait_hours is None else {
        "scheduling_strategy": custom_job.Scheduling.Strategy.FLEX_START,
        "max_wait_duration": int(wait_hours * 3600),
    }
    job.submit(service_account=f"{g['service_account']}@{g['project']}.iam.gserviceaccount.com",
               timeout=3 * 3600, **scheduling)
    print(f"submitted {job.resource_name} with image {tag}")


def _runs(g: dict) -> str:
    return f"gs://{g['bucket']}/request-extraction/runs"


def _models(g: dict) -> str:
    return f"gs://{g['bucket']}/request-extraction/models"


def merge(g: dict, run: str, tag: str | None, dtype: str) -> None:
    """Merge a training run's adapter into the base model, as a CPU job next to the data."""
    from google.cloud import aiplatform

    tag = tag or LAST_IMAGE.read_text().strip()
    spec = {"machine_spec": g["machine"]["cpu"], "replica_count": 1,
            "container_spec": {"image_uri": image_uri(g, tag), "command": ["python", "-m", "extraction.merge"],
                               "args": ["--adapter", f"{_runs(g)}/{run}/adapter", "--out", f"{_models(g)}/{run}-{dtype}",
                                        "--dtype", dtype]}}
    aiplatform.init(project=g["project"], location=g["region"],
                    staging_bucket=f"gs://{g['bucket']}/request-extraction/staging")
    job = aiplatform.CustomJob(display_name=f"merge-{run}", worker_pool_specs=[spec],
                               labels={"app": "atlas", "experiment": "request-extraction"})
    job.run(service_account=f"{g['service_account']}@{g['project']}.iam.gserviceaccount.com", timeout=3600)
    print(f"merged model at {_models(g)}/{run}-{dtype}/")


def register(g: dict, run: str, tag: str | None, dtype: str, parent: str | None) -> None:
    """Add the merged model to the Model Registry with the serving entrypoint of the same image."""
    from google.cloud import aiplatform

    tag = tag or LAST_IMAGE.read_text().strip()
    aiplatform.init(project=g["project"], location=g["region"])
    model = aiplatform.Model.upload(
        display_name="atlas-request-extraction", artifact_uri=f"{_models(g)}/{run}-{dtype}/",
        parent_model=parent,  # a new version of an existing registry model
        serving_container_image_uri=image_uri(g, tag),
        serving_container_command=["python", "-m", "extraction.serve"],
        serving_container_ports=[8080], serving_container_predict_route="/predict",
        serving_container_health_route="/health",
        description=f"Qwen2.5-1.5B-Instruct + LoRA ({run}), merged in {dtype}: ATLAS request extraction",
        labels={"app": "atlas", "experiment": "request-extraction", "run": run.replace(".", "-")[:63]},
        version_aliases=["candidate"])
    print(f"registered {model.resource_name} version {model.version_id}")


def deploy(g: dict, model_id: str, machine: str, endpoint_id: str | None) -> None:
    """Deploy a model version; into an existing endpoint, it replaces what was there.

    The previous deployment is removed first: with a serving quota of one GPU there is no room to run
    both side by side, so the endpoint is down while the new replica starts.
    """
    from google.cloud import aiplatform

    aiplatform.init(project=g["project"], location=g["region"])
    model = aiplatform.Model(model_id)  # "<id>@<version>" picks a version
    if endpoint_id:
        endpoint = aiplatform.Endpoint(endpoint_id)
        for deployed in endpoint.list_models():
            endpoint.undeploy(deployed.id)
            print(f"undeployed previous deployment {deployed.id} ({deployed.display_name})", flush=True)
    else:
        endpoint = aiplatform.Endpoint.create(display_name="atlas-request-extraction",
                                              labels={"app": "atlas", "experiment": "request-extraction"})
    print(f"deploying to {endpoint.resource_name} (takes 10-30 minutes)", flush=True)
    m = g["serving"][machine]
    model.deploy(endpoint=endpoint, deployed_model_display_name=f"atlas-request-extraction-v{model.version_id}-{machine}",
                 machine_type=m["machine_type"], accelerator_type=m.get("accelerator_type"),
                 accelerator_count=m.get("accelerator_count", 0) or None,
                 min_replica_count=1, max_replica_count=1, traffic_percentage=100)
    print(f"deployed to {endpoint.resource_name}")


def undeploy(g: dict, endpoint_id: str) -> None:
    """Stop paying for the replica; the model stays in the registry."""
    from google.cloud import aiplatform

    aiplatform.init(project=g["project"], location=g["region"])
    endpoint = aiplatform.Endpoint(endpoint_id)
    endpoint.undeploy_all()
    endpoint.delete()
    print(f"undeployed and deleted {endpoint_id}; the model is still in the registry")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build")
    sub.add_parser("upload-data")
    train_parser = sub.add_parser("train")
    train_parser.add_argument("--config", type=Path, required=True)
    train_parser.add_argument("--machine", choices=["gpu", "t4", "cpu"], default="gpu")
    train_parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE")
    train_parser.add_argument("--tag", help="image tag; defaults to the last one built")
    train_parser.add_argument("--flex-start-hours", type=float, metavar="HOURS",
                              help="queue until a GPU is free (Dynamic Workload Scheduler), up to HOURS")
    train_parser.add_argument("--region", help="run the job here instead of the region in gcp.yaml")
    for name in ("merge", "register"):
        p = sub.add_parser(name)
        p.add_argument("--run", required=True, help="training run name (folder under runs/)")
        p.add_argument("--tag", help="image tag; defaults to the last one built")
        p.add_argument("--dtype", choices=["float32", "bfloat16"], default="float32")
        if name == "register":
            p.add_argument("--parent", help="registry model id to add this as a new version of")
    p = sub.add_parser("deploy")
    p.add_argument("--model", required=True, help="Model Registry id")
    p.add_argument("--machine", choices=["t4", "cpu"], default="t4")
    p.add_argument("--endpoint", help="existing endpoint id; replaces its current deployment")
    p = sub.add_parser("undeploy")
    p.add_argument("--endpoint", required=True)
    args = parser.parse_args()
    g = gcp()
    if args.command == "build":
        build(g)
    elif args.command == "upload-data":
        upload_data(g)
    elif args.command == "merge":
        merge(g, args.run, args.tag, args.dtype)
    elif args.command == "register":
        register(g, args.run, args.tag, args.dtype, args.parent)
    elif args.command == "deploy":
        deploy(g, args.model, args.machine, args.endpoint)
    elif args.command == "undeploy":
        undeploy(g, args.endpoint)
    else:
        train(g, args.config, args.machine, args.overrides, args.tag, args.flex_start_hours, args.region)


if __name__ == "__main__":
    main()
