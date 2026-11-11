"""Compare a predicted request JSON with the gold one, field by field.

Each request is flattened into leaves such as "target.port" or "specs[1].slo.p99_latency_ms".
A leaf is correct when the path and value both match; numbers compare by value, so 200 equals 200.0.
"""

import json
import re
from collections import defaultdict
from typing import Any

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse(text: str | None) -> dict[str, Any] | None:
    """Same contract as the agent: one JSON object, else None. Tolerates a markdown fence."""
    text = _FENCE.sub("", (text or "").strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def _norm(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 6)
    if isinstance(value, str):
        return value.strip()
    return value


def leaves(data: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(data, dict):
        if not data and prefix:
            return out  # an empty object states nothing
        for key, value in data.items():
            out.update(leaves(value, f"{prefix}.{key}" if prefix else key))
    elif isinstance(data, list):
        for i, value in enumerate(data):
            out.update(leaves(value, f"{prefix}[{i}]"))
    elif data is not None:
        out[prefix] = _norm(data)
    return out


def field_group(path: str) -> str:
    """'specs[1].slo.p99_latency_ms' -> 'slo.p99_latency_ms', for per-field reporting."""
    return re.sub(r"^specs\[\d+\]\.", "", path)


def score_one(gold: dict[str, Any], predicted: dict[str, Any] | None) -> dict[str, Any]:
    gold_leaves = leaves(gold)
    pred_leaves = leaves(predicted) if predicted is not None else {}
    correct = {p for p, v in pred_leaves.items() if gold_leaves.get(p, object()) == v}
    invented = sorted(p for p in pred_leaves if p not in gold_leaves)
    wrong = sorted(p for p in pred_leaves if p in gold_leaves and p not in correct)
    missed = sorted(p for p in gold_leaves if p not in pred_leaves)
    return {
        "valid_json": predicted is not None,
        "exact_match": predicted is not None and pred_leaves == gold_leaves,
        "campaign_count_ok": predicted is not None
        and len(predicted.get("specs") or []) == len(gold.get("specs") or []),
        "tp": len(correct), "pred": len(pred_leaves), "gold": len(gold_leaves),
        "invented": invented, "wrong": wrong, "missed": missed,
        "correct_paths": sorted(correct), "gold_paths": sorted(gold_leaves),
    }


def _f1(tp: int, pred: int, gold: int) -> tuple[float, float, float]:
    precision = tp / pred if pred else (1.0 if not gold else 0.0)
    recall = tp / gold if gold else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def aggregate(scores: list[dict[str, Any]]) -> dict[str, float]:
    """Summary metrics for one model on one test split."""
    n = len(scores) or 1
    tp = sum(s["tp"] for s in scores)
    pred = sum(s["pred"] for s in scores)
    gold = sum(s["gold"] for s in scores)
    precision, recall, f1 = _f1(tp, pred, gold)
    return {
        "valid_json_rate": sum(s["valid_json"] for s in scores) / n,
        "exact_match_rate": sum(s["exact_match"] for s in scores) / n,
        "campaign_count_accuracy": sum(s["campaign_count_ok"] for s in scores) / n,
        "field_precision": precision,
        "field_recall": recall,
        "field_f1": f1,
        # Share of requests where the model added a value the user never stated.
        "invented_field_rate": sum(bool(s["invented"]) for s in scores) / n,
    }


def per_field_f1(scores: list[dict[str, Any]]) -> dict[str, float]:
    tp: dict[str, int] = defaultdict(int)
    gold: dict[str, int] = defaultdict(int)
    pred: dict[str, int] = defaultdict(int)
    for s in scores:
        for p in s["correct_paths"]:
            tp[field_group(p)] += 1
        for p in s["gold_paths"]:
            gold[field_group(p)] += 1
        for p in s["correct_paths"] + s["invented"] + s["wrong"]:
            pred[field_group(p)] += 1
    return {f: _f1(tp[f], pred[f], gold[f])[2] for f in sorted(set(gold) | set(pred))}
