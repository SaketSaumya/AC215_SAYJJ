"""Score a model's answers on the test split and log them to W&B under the same metric names.

Every model variant (small base, small fine-tuned, Gemini) is its own W&B run in one group, so the
runs line up in W&B's comparison table and charts.
"""

import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

from . import scoring


def read_jsonl(path: Path | str) -> list[dict[str, Any]]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def score_rows(rows: list[dict[str, Any]], texts: list[str]) -> list[dict[str, Any]]:
    return [scoring.score_one(row["output"], scoring.parse(text)) for row, text in zip(rows, texts)]


def summary(rows: list[dict[str, Any]], scores: list[dict[str, Any]], seconds: float) -> dict[str, float]:
    metrics = {f"test/{k}": v for k, v in scoring.aggregate(scores).items()}
    by_scenario: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row, score in zip(rows, scores):
        by_scenario[row["scenario"]].append(score)
    for scenario, group in sorted(by_scenario.items()):
        agg = scoring.aggregate(group)
        metrics[f"scenario/{scenario}/exact_match_rate"] = agg["exact_match_rate"]
        metrics[f"scenario/{scenario}/field_f1"] = agg["field_f1"]
    for field, f1 in scoring.per_field_f1(scores).items():
        metrics[f"field/{field}"] = f1
    metrics["test/examples"] = len(rows)
    metrics["test/seconds_per_request"] = seconds / max(len(rows), 1)
    return metrics


def log_to_wandb(run: Any, rows: list[dict[str, Any]], texts: list[str], seconds: float) -> dict[str, float]:
    import wandb

    scores = score_rows(rows, texts)
    metrics = summary(rows, scores, seconds)
    run.summary.update(metrics)
    run.log({k: v for k, v in metrics.items() if k.startswith("test/")})

    table = wandb.Table(columns=["id", "scenario", "message", "draft", "gold", "prediction",
                                 "valid_json", "exact_match", "invented", "wrong", "missed"])
    for row, text, score in zip(rows, texts, scores):
        table.add_data(row["id"], row["scenario"], row["message"], json.dumps(row["draft"]),
                       json.dumps(row["output"], ensure_ascii=False), text, score["valid_json"],
                       score["exact_match"], ", ".join(score["invented"]), ", ".join(score["wrong"]),
                       ", ".join(score["missed"]))
    fields = wandb.Table(columns=["field", "f1"],
                         data=[[k.removeprefix("field/"), v] for k, v in metrics.items() if k.startswith("field/")])
    scenarios = wandb.Table(columns=["scenario", "exact_match_rate"],
                            data=[[k.split("/")[1], v] for k, v in metrics.items()
                                  if k.startswith("scenario/") and k.endswith("exact_match_rate")])
    run.log({
        "test/predictions": table,
        "test/field_f1_chart": wandb.plot.bar(fields, "field", "f1", title="F1 per field"),
        "test/scenario_chart": wandb.plot.bar(scenarios, "scenario", "exact_match_rate",
                                              title="Exact match per scenario"),
    })
    return metrics


def timed(fn: Callable[[], list[str]]) -> tuple[list[str], float]:
    start = time.perf_counter()
    texts = fn()
    return texts, time.perf_counter() - start
