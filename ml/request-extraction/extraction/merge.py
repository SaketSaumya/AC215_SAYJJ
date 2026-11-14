"""Merge a LoRA adapter into its base model: one standalone model folder that serving can load.

    python -m extraction.merge --adapter gs://<bucket>/request-extraction/runs/<run>/adapter \
                               --out gs://<bucket>/request-extraction/models/<name>

Run as a Vertex AI CPU job (`python -m extraction.submit merge`) so the weights stay inside GCP.
"""

import argparse
import json

from .train import local_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--adapter", required=True, help="adapter folder (local or gs://)")
    parser.add_argument("--out", required=True, help="merged model folder (local or gs://)")
    # float32 by default: the merged weights are then exactly base + adapter. bfloat16 halves the folder
    # (2.9 GB against 6.2 GB) at the cost of rounding every weight.
    parser.add_argument("--dtype", default="float32", choices=["float32", "bfloat16"],
                        help="dtype the merged weights are saved in; merging itself happens in float32")
    args = parser.parse_args()

    import torch
    from peft import AutoPeftModelForCausalLM
    from transformers import AutoTokenizer

    adapter, out = local_path(args.adapter), local_path(args.out)
    model = AutoPeftModelForCausalLM.from_pretrained(adapter, dtype=torch.float32)
    base_model = model.peft_config["default"].base_model_name_or_path
    merged = model.merge_and_unload().to(getattr(torch, args.dtype))
    out.mkdir(parents=True, exist_ok=True)
    merged.save_pretrained(out)
    AutoTokenizer.from_pretrained(adapter).save_pretrained(out)
    (out / "atlas_model.json").write_text(json.dumps({
        "base_model": base_model, "adapter": args.adapter, "dtype": args.dtype,
        "prompt_format": "extraction.prompts.short_messages",
    }, indent=1))
    print(f"merged {base_model} + {args.adapter} -> {args.out}")


if __name__ == "__main__":
    main()
