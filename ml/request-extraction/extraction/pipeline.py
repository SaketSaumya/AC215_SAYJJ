"""The request-extraction workflow as one Vertex AI (Agent Platform) pipeline.

    generate data -> train and evaluate -> check metrics -> merge the adapter (only if the check passes)

Each step runs the same image and the same modules as the manual commands in extraction.submit.

    pip install kfp
    python -m extraction.pipeline compile            # writes pipeline.yaml, starts nothing
    python -m extraction.pipeline run                # compiles and submits one run
    python -m extraction.pipeline run --param run_name=my-run --param min_field_f1=0.97

Project, region, bucket and machine sizes come from configs/gcp.yaml. The image tag defaults to the last
one built by `python -m extraction.submit build`.
"""

import argparse
from pathlib import Path

import yaml

from .submit import HERE, LAST_IMAGE, gcp, image_uri

NAME = "atlas-request-extraction"
CONFIG = "configs/qwen2.5-1.5b-lora.yaml"
SPEC = HERE / "pipeline.yaml"


def build(g: dict, tag: str):
    """The pipeline function for one image tag. Paths and machine sizes are fixed when it is compiled."""
    from kfp import dsl

    image = image_uri(g, tag)
    base = f"gs://{g['bucket']}/request-extraction"
    train_machine, cpu_machine = g["pipeline"]["train"], g["pipeline"]["cpu"]
    # A T4 has 16 GB and no bf16, so it trains in fp16 with a smaller evaluation batch (as in submit.py).
    t4 = ["--set", "train.bf16=false", "--set", "train.fp16=true", "--set", "eval.batch_size=8"] \
        if train_machine["accelerator_type"] == "NVIDIA_TESLA_T4" else []

    @dsl.container_component
    def generate_data(out_dir: str, seed: int, source_uri: str):
        return dsl.ContainerSpec(image=image, command=["python", "-m", "extraction.prepare"],
                                 args=["--out", out_dir, "--seed", seed, "--source", source_uri])

    @dsl.container_component
    def train_and_evaluate(run_name: str, data_dir: str, output_dir: str):
        """Scores the base model, trains the adapter, scores it on the test split and writes metrics.json."""
        return dsl.ContainerSpec(
            image=image, command=["python", "-m", "extraction.train"],
            args=["--config", CONFIG, "--set", dsl.ConcatPlaceholder(["run_name=", run_name]),
                  "--set", dsl.ConcatPlaceholder(["data_dir=", data_dir]),
                  "--set", dsl.ConcatPlaceholder(["output_dir=", output_dir]), *t4])

    @dsl.component(base_image="python:3.11-slim")
    def check_metrics(metrics_uri: str, min_valid_json_rate: float, min_field_f1: float,
                      max_invented_field_rate: float) -> str:
        """'pass' when every test metric is within its limit, else 'fail'. Reads the file train.py wrote."""
        import json

        with open("/gcs/" + metrics_uri.removeprefix("gs://")) as f:
            metrics = json.load(f)
        checks = {
            "test/valid_json_rate": metrics["test/valid_json_rate"] >= min_valid_json_rate,
            "test/field_f1": metrics["test/field_f1"] >= min_field_f1,
            "test/invented_field_rate": metrics["test/invented_field_rate"] <= max_invented_field_rate,
        }
        for name, ok in checks.items():
            print(f"{name} = {metrics[name]:.4f}: {'ok' if ok else 'outside the limit'}")
        return "pass" if all(checks.values()) else "fail"

    @dsl.container_component
    def merge_adapter(adapter: str, out: str, dtype: str):
        return dsl.ContainerSpec(image=image, command=["python", "-m", "extraction.merge"],
                                 args=["--adapter", adapter, "--out", out, "--dtype", dtype])

    @dsl.pipeline(name=NAME, description="Request extraction: generate data, fine-tune with LoRA, evaluate, "
                                         "and merge the adapter when the test metrics are within their limits.")
    def pipeline(run_name: str = "qwen2.5-1.5b-lora-r16-pipeline", data_version: str = g["data_version"],
                 data_seed: int = 7, dtype: str = "float32", source_uri: str = "", min_valid_json_rate: float = 0.99,
                 min_field_f1: float = 0.95, max_invented_field_rate: float = 0.15):
        data = f"{base}/data/{data_version}"
        run = f"{base}/runs/{run_name}"

        # Inside a step Cloud Storage is mounted at /gcs; generate.py takes a plain folder.
        generate = generate_data(out_dir=f"/gcs/{g['bucket']}/request-extraction/data/{data_version}",
                                 seed=data_seed, source_uri=source_uri)
        generate.set_display_name("Generate dataset")

        train = train_and_evaluate(run_name=run_name, data_dir=data, output_dir=f"{base}/runs")
        train.set_display_name("Train and evaluate").after(generate)
        train.set_cpu_limit(train_machine["cpu"]).set_memory_limit(train_machine["memory"])
        train.set_accelerator_type(train_machine["accelerator_type"])
        train.set_accelerator_limit(train_machine["accelerator_count"])
        train.set_env_variable("WANDB_API_KEY_SECRET",
                               f"projects/{g['project']}/secrets/{g['wandb_secret']}/versions/latest")

        check = check_metrics(metrics_uri=f"{run}/metrics.json", min_valid_json_rate=min_valid_json_rate,
                              min_field_f1=min_field_f1, max_invented_field_rate=max_invented_field_rate)
        check.set_display_name("Check test metrics").after(train)

        with dsl.If(check.output == "pass", name="metrics-pass"):
            merge = merge_adapter(adapter=f"{run}/adapter", out=f"{base}/models/{run_name}-{dtype}", dtype=dtype)
            merge.set_display_name("Merge adapter into base model")
            merge.set_cpu_limit(cpu_machine["cpu"]).set_memory_limit(cpu_machine["memory"])

    return pipeline


def resolve_tag(tag: str | None) -> str:
    if tag:
        return tag
    if not LAST_IMAGE.is_file():
        raise SystemExit("no image built yet: run `python -m extraction.submit build` or pass --tag")
    return LAST_IMAGE.read_text().strip()


def compile_spec(g: dict, tag: str, out: Path) -> Path:
    from kfp import compiler

    compiler.Compiler().compile(build(g, tag), str(out))
    print(f"compiled {out} for image {tag}")
    return out


def parameters(items: list[str]) -> dict:
    """KEY=VALUE pairs; values are read as YAML, so 0.97 is a number and my-run a string."""
    return {key: yaml.safe_load(value) for key, _, value in (item.partition("=") for item in items)}


def job(g: dict, spec: Path, values: dict):
    from google.cloud import aiplatform

    aiplatform.init(project=g["project"], location=g["region"])
    # Caching is off: the steps write to Cloud Storage and W&B, which the pipeline does not track as outputs.
    return aiplatform.PipelineJob(
        display_name=NAME, template_path=str(spec), parameter_values=values, enable_caching=False,
        pipeline_root=f"gs://{g['bucket']}/request-extraction/pipelines",
        labels={"app": "atlas", "experiment": "request-extraction"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("compile", "run"):
        p = sub.add_parser(name)
        p.add_argument("--tag", help="image tag; defaults to the last one built")
        p.add_argument("--out", type=Path, default=SPEC, help="where the compiled pipeline is written")
        if name == "run":
            p.add_argument("--param", dest="params", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args()
    g = gcp()
    spec = compile_spec(g, resolve_tag(args.tag), args.out)
    if args.command == "run":
        pipeline_job = job(g, spec, parameters(args.params))
        pipeline_job.submit(service_account=f"{g['service_account']}@{g['project']}.iam.gserviceaccount.com")
        print(f"submitted {pipeline_job.resource_name}")


if __name__ == "__main__":
    main()
