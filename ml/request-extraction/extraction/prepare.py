"""Prepare generated or supplied JSONL splits and record a reproducible dataset fingerprint."""

import argparse
import hashlib
import json
from pathlib import Path

from . import generate, prompts
from .train import local_path


def prepare(out: Path, source: Path | None = None, seed: int = 7):
    if source is None:
        generated = generate.generate(seed, {"train": 1600, "val": 200, "test": 250})
    else:
        generated = {split: [json.loads(line) for line in (source / f"{split}.jsonl").read_text().splitlines()
                             if line.strip()] for split in ("train", "val", "test")}
    seen = set()
    encoded = {}
    for split in ("train", "val", "test"):
        rows = generated[split]
        if not rows:
            raise ValueError(f"Empty {split} split")
        identities = set()
        for row in rows:
            if (not isinstance(row.get("draft"), dict) or not isinstance(row.get("output"), dict)
                    or not isinstance(row.get("message"), str) or not isinstance(row.get("questions"), list)):
                raise ValueError(f"Invalid training example in {split}")
            identity = json.dumps([row["draft"], row["questions"], row["message"]], sort_keys=True)
            if identity in seen:
                raise ValueError("Example leaks across train/validation/test splits")
            identities.add(identity)
        seen.update(identities)
        encoded[split] = "".join(json.dumps(prompts.in_training_order(row)) + "\n" for row in rows)
    # Validate every split before writing anything. Output is a unique pipeline-run directory.
    out.mkdir(parents=True, exist_ok=True)
    for split, text in encoded.items():
        (out / f"{split}.jsonl").write_text(text)
    manifest = {"source": str(source) if source else "generated", "seed": seed,
                "counts": {k: len(v) for k, v in generated.items()},
                "sha256": hashlib.sha256("".join(encoded.values()).encode()).hexdigest()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--source", default="")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    prepare(local_path(args.out), local_path(args.source) if args.source else None, args.seed)


if __name__ == "__main__":
    main()
