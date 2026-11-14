"""Fine-tune a small instruct model with LoRA for request extraction, tracked in W&B.

One invocation produces two W&B runs in the same group:
  <run_name>-base   the base model with the production prompt (the "no fine-tuning" baseline)
  <run_name>        LoRA training curves, then the fine-tuned model on the same test split

    python -m extraction.train --config configs/smoke-cpu.yaml
    python -m extraction.train --config configs/qwen2.5-1.5b-lora.yaml --set train.epochs=2

On Vertex AI (Agent Platform) gs:// paths are read and written through the /gcs mount.
"""

import argparse
import hashlib
import json
import os
import random
from pathlib import Path
from typing import Any

import yaml

from . import evaluate, prompts


def load_config(path: Path, overrides: list[str]) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text())
    for item in overrides:
        key, _, raw = item.partition("=")
        node = config
        *parents, leaf = key.split(".")
        for part in parents:
            node = node.setdefault(part, {})
        node[leaf] = yaml.safe_load(raw)
    return config


def local_path(path: str) -> Path:
    """gs://bucket/x -> /gcs/bucket/x inside a Vertex job, where Cloud Storage is mounted."""
    if path.startswith("gs://"):
        mounted = Path("/gcs") / path.removeprefix("gs://")
        if not Path("/gcs").is_dir():
            raise SystemExit(f"{path} is only readable inside a Vertex job; use a local path here")
        return mounted
    return Path(path)


def ensure_wandb_key() -> None:
    """Locally the key comes from the environment; in a Vertex job, from Secret Manager."""
    if os.environ.get("WANDB_API_KEY"):
        return
    secret = os.environ.get("WANDB_API_KEY_SECRET")
    if not secret:
        raise SystemExit("set WANDB_API_KEY, or WANDB_API_KEY_SECRET to a Secret Manager version name")
    from google.cloud import secretmanager

    response = secretmanager.SecretManagerServiceClient().access_secret_version(name=secret)
    os.environ["WANDB_API_KEY"] = response.payload.data.decode().strip()


def load_split(data_dir: Path, split: str, limit: int | None) -> list[dict[str, Any]]:
    rows = evaluate.read_jsonl(data_dir / f"{split}.jsonl")
    return rows[:limit] if limit else rows


def data_hash(data_dir: Path) -> str:
    digest = hashlib.sha256()
    for name in ("train.jsonl", "val.jsonl", "test.jsonl"):
        digest.update((data_dir / name).read_bytes())
    return digest.hexdigest()[:16]


def to_sft(rows: list[dict[str, Any]]):
    from datasets import Dataset

    return Dataset.from_list([
        {"prompt": prompts.short_messages(r),
         "completion": [{"role": "assistant", "content": prompts.target_text(r)}]}
        for r in rows
    ])


def generate(model, tokenizer, conversations: list[list[dict[str, str]]], max_new_tokens: int,
             batch_size: int) -> list[str]:
    import torch

    tokenizer.padding_side = "left"  # decoder-only models generate from the right edge
    model.eval()
    texts: list[str] = []
    for i in range(0, len(conversations), batch_size):
        batch = [tokenizer.apply_chat_template(c, add_generation_prompt=True, tokenize=False)
                 for c in conversations[i:i + batch_size]]
        encoded = tokenizer(batch, return_tensors="pt", padding=True).to(model.device)
        with torch.no_grad():
            output = model.generate(**encoded, max_new_tokens=max_new_tokens, do_sample=False,
                                    pad_token_id=tokenizer.pad_token_id)
        texts += tokenizer.batch_decode(output[:, encoded["input_ids"].shape[1]:], skip_special_tokens=True)
        print(f"  generated {len(texts)}/{len(conversations)}", flush=True)
    tokenizer.padding_side = "right"
    return texts


def _cuda_diagnosis() -> str:
    """Why torch sees no GPU: the driver nvidia-smi reports and the error torch hides behind is_available()."""
    import subprocess

    import torch

    try:
        smi = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=30).stdout.strip() or "no GPU listed"
    except (OSError, subprocess.TimeoutExpired) as e:
        smi = f"nvidia-smi unavailable ({e})"
    try:
        torch.cuda.init()
        error = "none"
    except Exception as e:  # noqa: BLE001 - reported, then the job stops
        error = f"{type(e).__name__}: {e}"
    mounted = sorted(str(p) for p in Path("/usr/local/nvidia").rglob("libcuda.so*"))[:3] \
        if Path("/usr/local/nvidia").is_dir() else "no /usr/local/nvidia"
    return (f"nvidia-smi: {smi}; torch.cuda.init: {error}; driver mount: {mounted}; "
            f"LD_LIBRARY_PATH={os.environ.get('LD_LIBRARY_PATH', '')}; /dev/nvidia*: "
            f"{sorted(str(p) for p in Path('/dev').glob('nvidia*'))[:4]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args()
    config = load_config(args.config, args.overrides)
    ensure_wandb_key()

    import torch
    import wandb
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, set_seed
    from trl import SFTConfig, SFTTrainer

    seed = config["seed"]
    random.seed(seed)
    set_seed(seed)
    data_dir = local_path(config["data_dir"])
    limits = config.get("limits") or {}
    train_rows = load_split(data_dir, "train", limits.get("train"))
    val_rows = load_split(data_dir, "val", limits.get("val"))
    test_rows = load_split(data_dir, "test", limits.get("test"))
    run_name = config["run_name"]
    output_dir = local_path(config["output_dir"]) / run_name
    output_dir.mkdir(parents=True, exist_ok=True)

    tcfg, ecfg, wcfg = config["train"], config["eval"], config["wandb"]
    if config.get("require_gpu") and not torch.cuda.is_available():
        raise SystemExit(f"no CUDA device (torch {torch.__version__}, built for CUDA {torch.version.cuda}): "
                         f"{_cuda_diagnosis()}")
    use_bf16 = bool(tcfg.get("bf16")) and torch.cuda.is_available()
    # T4s have no bf16: keep fp32 weights and train with fp16 mixed precision instead.
    use_fp16 = bool(tcfg.get("fp16")) and torch.cuda.is_available() and not use_bf16
    run_config = {**config, "data_sha256": data_hash(data_dir), "cuda": torch.cuda.is_available(),
                  "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                  "git_commit": os.environ.get("GIT_COMMIT", "unknown"),
                  "vertex_job": os.environ.get("CLOUD_ML_JOB_ID")}
    init = dict(entity=wcfg["entity"], project=wcfg["project"], group=config["group"],
                tags=wcfg.get("tags", []), config=run_config)

    tokenizer = AutoTokenizer.from_pretrained(config["base_model"])
    model = AutoModelForCausalLM.from_pretrained(
        config["base_model"], dtype=torch.bfloat16 if use_bf16 else torch.float32,
        device_map="auto" if torch.cuda.is_available() else None)

    if ecfg.get("base", True):
        # Baseline: the same small model with the long production prompt (rules and examples).
        run = wandb.init(name=f"{run_name}-base", job_type="eval", **init)
        run.config.update({"variant": "small-base-production-prompt"})
        conversations = [[{"role": "user", "content": prompts.production_prompt(r)}] for r in test_rows]
        texts, seconds = evaluate.timed(lambda: generate(
            model, tokenizer, conversations, ecfg["max_new_tokens"], ecfg["batch_size"]))
        metrics = evaluate.log_to_wandb(run, test_rows, texts, seconds)
        print("base:", json.dumps({k: v for k, v in metrics.items() if k.startswith("test/")}, indent=1))
        run.finish()

    run = wandb.init(name=run_name, job_type="train", **init)
    run.config.update({"variant": "small-lora-short-prompt"})
    dataset = wandb.Artifact("request-extraction-data", type="dataset",
                             metadata={"sha256": run_config["data_sha256"], "train": len(train_rows),
                                       "val": len(val_rows), "test": len(test_rows)})
    for name in ("train.jsonl", "val.jsonl", "test.jsonl"):
        dataset.add_file(str(data_dir / name))
    if not run.offline:  # artifacts need a server; offline runs are local dry runs
        run.use_artifact(dataset)

    lcfg = config["lora"]
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=to_sft(train_rows),
        eval_dataset=to_sft(val_rows),
        peft_config=LoraConfig(r=lcfg["r"], lora_alpha=lcfg["alpha"], lora_dropout=lcfg["dropout"],
                               target_modules=lcfg["target_modules"], task_type="CAUSAL_LM"),
        args=SFTConfig(
            output_dir=str(output_dir / "checkpoints"),
            run_name=run_name,
            report_to="wandb",
            seed=seed,
            num_train_epochs=tcfg["epochs"],
            max_steps=tcfg.get("max_steps", -1),
            learning_rate=tcfg["learning_rate"],
            per_device_train_batch_size=tcfg["batch_size"],
            per_device_eval_batch_size=tcfg["batch_size"],
            gradient_accumulation_steps=tcfg["grad_accum"],
            warmup_steps=tcfg["warmup_steps"],
            lr_scheduler_type="cosine",
            max_length=tcfg["max_length"],
            completion_only_loss=True,  # learn the JSON answer, not the prompt
            eval_strategy="steps",
            eval_steps=tcfg["eval_steps"],
            logging_steps=tcfg["logging_steps"],
            save_strategy="no",
            bf16=use_bf16,
            fp16=use_fp16,
            use_cpu=not torch.cuda.is_available(),
        ),
    )
    trainer.train()

    texts, seconds = evaluate.timed(lambda: generate(
        trainer.model, tokenizer, [prompts.short_messages(r) for r in test_rows],
        ecfg["max_new_tokens"], ecfg["batch_size"]))
    metrics = evaluate.log_to_wandb(run, test_rows, texts, seconds)
    print("tuned:", json.dumps({k: v for k, v in metrics.items() if k.startswith("test/")}, indent=1))

    adapter_dir = output_dir / "adapter"
    trainer.model.save_pretrained(adapter_dir)
    tokenizer.save_pretrained(adapter_dir)
    (output_dir / "metrics.json").write_text(json.dumps(metrics, indent=1))
    model_artifact = wandb.Artifact(f"{run_name}-adapter", type="model",
                                    metadata={"base_model": config["base_model"], **lcfg})
    model_artifact.add_dir(str(adapter_dir))
    if not run.offline:
        run.log_artifact(model_artifact)
    run.finish()


if __name__ == "__main__":
    main()
