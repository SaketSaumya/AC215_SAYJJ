"""Basic Result Processor (placeholder until Yuanke's processor lands): k6 output → experiment evidence.

Reads the Executor's raw k6 metrics (NDJSON, one point per request and metric) and keeps only the measurement phase
(the k6 script tags requests `phase=warmup|measurement`). Execution status, data quality and SLO results stay
separate fields, as in the coordinator's EvidenceReply draft.
"""

import gzip
import json
import math
import shutil
from pathlib import Path
from typing import Any

SLO_LIMITS = {"p95_latency_ms": "p95", "p99_latency_ms": "p99", "max_error_rate": "error_rate"}


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]  # nearest rank


def read_measurement(path: Path) -> dict[str, Any]:
    durations: list[float] = []
    statuses: dict[str, int] = {}  # HTTP status -> requests ("0": no response at all)
    failed = requests = dropped = 0
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if '"Point"' not in line:
                continue
            point = json.loads(line)
            metric, data = point.get("metric"), point.get("data") or {}
            if metric == "dropped_iterations":
                dropped += int(data.get("value") or 0)
                continue
            if (data.get("tags") or {}).get("phase") != "measurement":
                continue
            if metric == "http_req_duration":
                durations.append(float(data["value"]))
            elif metric == "http_reqs":
                requests += int(data.get("value") or 0)
                code = str((data.get("tags") or {}).get("status") or "0")
                statuses[code] = statuses.get(code, 0) + int(data.get("value") or 0)
            elif metric == "http_req_failed":
                failed += 1 if data.get("value") else 0
    return {"durations": durations, "requests": requests, "failed": failed, "dropped": dropped, "statuses": statuses}


def process(request: dict[str, Any], artifacts_root: Path) -> dict[str, Any]:
    run = request.get("execution_result") or {}
    load = (request.get("experiment_spec") or {}).get("load") or {}
    slo = (request.get("campaign_spec") or {}).get("slo") or {}
    offered = float(load.get("rate_rps") or 0)
    seconds = float(load.get("duration_seconds") or 0)
    status = run.get("status")
    base = {"experiment_id": request.get("experiment_id"), "run_id": request.get("run_id"), "execution_status": status}

    raw = ((run.get("result") or {}).get("artifacts") or {}).get("raw_metrics")
    path = Path(raw).resolve() if raw else None
    if path is not None and not path.is_relative_to(artifacts_root.resolve()):
        path = None  # only read the Executor's own artifact store
    cache = path.with_name("evidence.json") if path is not None else None
    if cache is not None and cache.is_file():  # processed before: same answer (idempotent)
        return json.loads(cache.read_text())
    if path is not None and not path.is_file() and path.with_suffix(".json.gz").is_file():
        path = path.with_suffix(".json.gz")
    if status != "SUCCEEDED" or path is None or not path.is_file():
        issue = f"run {status}" if status != "SUCCEEDED" else "no k6 metrics file"
        return {
            **base,
            "quality": {"status": "INVALID", "issues": [issue], "retryable": status == "TIMED_OUT"},
            "slo_results": [],
            "offered_rps": offered,
            "achieved_rps": None,
            "metrics": [],
        }

    m = read_measurement(path)
    count = m["requests"] or len(m["durations"])
    achieved = count / seconds if seconds else None
    observed = {
        "p95": _percentile(m["durations"], 0.95),
        "p99": _percentile(m["durations"], 0.99),
        "error_rate": (m["failed"] / count) if count else None,
    }
    issues = []
    if not count:
        quality = "INVALID"
        issues.append("no requests in the measurement phase")
    elif achieved is not None and achieved < 0.9 * offered:
        quality = "PARTIAL"
        issues.append(f"achieved {achieved:.1f} rps of {offered:g} offered ({m['dropped']} iterations dropped)")
    else:
        quality = "VALID"
    slo_results = []
    for name, key in SLO_LIMITS.items():
        limit, value = slo.get(name), observed[key]
        if limit is not None and value is not None:
            slo_results.append(
                {
                    "slo": name,
                    "limit": limit,
                    "observed": round(value, 4),
                    "status": "PASS" if value <= limit else "FAIL",
                }
            )
    metrics = [
        {"name": "LATENCY", "type": "p95", "value": observed["p95"], "unit": "ms"},
        {"name": "LATENCY", "type": "p99", "value": observed["p99"], "unit": "ms"},
        {"name": "ERRORS", "type": "error_rate", "value": observed["error_rate"], "unit": "ratio"},
        {"name": "THROUGHPUT", "type": "achieved_rps", "value": achieved, "unit": "rps"},
    ]
    evidence = {
        **base,
        "quality": {"status": quality, "issues": issues},
        "slo_results": slo_results,
        "offered_rps": offered,
        "achieved_rps": round(achieved, 2) if achieved is not None else None,
        "metrics": [x for x in metrics if x["value"] is not None],
        "requests": count,
        "status_codes": dict(sorted(m["statuses"].items())),  # tells a rejected request (4xx) from overload
        "dropped_iterations": m["dropped"],
        "measurement_seconds": seconds,
    }
    cache.write_text(json.dumps(evidence))
    if path.suffix == ".json":  # raw k6 points are ~40 MB per run; keep them compressed (about 10x smaller)
        with path.open("rb") as source, gzip.open(path.with_suffix(".json.gz"), "wb") as target:
            shutil.copyfileobj(source, target)
        path.unlink()
    return evidence
