"""Convert raw k6 artifacts into structured experiment evidence.

Read plain or gzip-compressed NDJSON and use measurement-phase HTTP samples to
compute p95/p99 latency, error rate, achieved RPS, and HTTP status counts. Report
dropped iterations across the artifact separately; they are not phase-filtered.

Keep execution status, measurement quality, and SLO outcomes separate. Missing,
unreadable, or malformed artifacts produce INVALID evidence. Missing or incomplete
metric samples remain unknown, and affected SLOs are NOT_EVALUATED rather than
treated as zero, PASS, or FAIL. Successful runs with usable but incomplete data
are PARTIAL; the existing achieved-rate shortfall check also marks them PARTIAL.

Restrict artifact reads to the configured root, reuse cached evidence on repeated
calls, and retain raw data in gzip form after processing. Damaged input is left
untouched. Return evidence to the Coordinator for database persistence; this
module does not run load tests or generate model-based analysis.

When the Executor uploaded the run's files, the evidence names those durable
copies under `artifacts`, so a stored result can be traced back to its raw data.
Fetching a missing local file from the bucket happens before this module is
called (see retrieval.py); here every read is a local file.

Sample-size thresholds, generator resource checks, and phase-specific dropped
iteration accounting are not implemented here yet.
"""

import gzip
import json
import logging
import math
import shutil
import zlib
from pathlib import Path
from typing import Any

SLO_LIMITS = {"p95_latency_ms": "p95", "p99_latency_ms": "p99", "max_error_rate": "error_rate"}
log = logging.getLogger(__name__)


def _slo_results(slo: dict[str, Any], observed: dict[str, Any], *, valid: bool) -> list[dict[str, Any]]:
    """Report every configured SLO, including those with insufficient evidence.

    Missing measurements are unknown, not zero and not a target-service failure.
    INVALID evidence never supports a numerical pass/fail verdict.
    """
    results = []
    for name, key in SLO_LIMITS.items():
        limit, value = slo.get(name), observed.get(key)
        if limit is None:
            continue
        results.append(
            {
                "slo": name,
                "limit": limit,
                "observed": round(value, 4) if value is not None else None,
                "status": ("PASS" if value <= limit else "FAIL") if valid and value is not None else "NOT_EVALUATED",
            }
        )
    return results


def _remote_references(run: dict[str, Any]) -> dict[str, str]:
    """The gs:// copies the Executor reported for this run, by artifact name."""
    remote = (run.get("result") or {}).get("remote_artifacts") or {}
    if not isinstance(remote, dict):
        return {}
    return {name: uri for name, uri in remote.items() if isinstance(uri, str) and uri.startswith("gs://")}


def cached_evidence(raw_metrics: Path) -> dict[str, Any] | None:
    """Evidence already computed for this raw metrics file, or None when there is none that can be reused.

    A truncated or foreign `evidence.json` is not a cache: the evidence is rebuilt from the raw data.
    """
    try:
        cached = json.loads(raw_metrics.with_name("evidence.json").read_text())
    except (OSError, ValueError):
        return None
    return cached if isinstance(cached, dict) and isinstance(cached.get("quality"), dict) else None


def _metric_value(data: dict[str, Any], metric: str) -> float:
    """Reject malformed samples instead of silently turning them into successes."""
    value = data.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"invalid value for {metric}")
    if metric in {"http_reqs", "dropped_iterations"} and value != int(value):
        raise ValueError(f"non-integer count for {metric}")
    if metric == "http_req_failed" and value not in (0, 1):
        raise ValueError("http_req_failed must be 0 or 1")
    return value


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]  # nearest rank


def read_measurement(path: Path) -> dict[str, Any]:
    durations: list[float] = []
    statuses: dict[str, int] = {}  # HTTP status -> requests ("0": no response at all)
    failed = requests = dropped = failure_samples = 0
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            # Parse every nonempty line: a truncated line may not contain "Point"
            # at all. Skipping it would make a damaged file look complete.
            point = json.loads(line)
            if not isinstance(point, dict):
                raise ValueError("k6 record must be an object")
            if point.get("type") != "Point":
                continue  # k6 also emits metric-definition records
            metric, data = point.get("metric"), point.get("data")
            if not isinstance(data, dict) or not isinstance(data.get("tags", {}), dict):
                raise ValueError("invalid k6 point data or tags")
            if metric == "dropped_iterations":
                dropped += int(_metric_value(data, metric))
                continue
            if (data.get("tags") or {}).get("phase") != "measurement":
                continue
            if metric == "http_req_duration":
                durations.append(float(_metric_value(data, metric)))
            elif metric == "http_reqs":
                value = int(_metric_value(data, metric))
                requests += value
                code = str((data.get("tags") or {}).get("status") or "0")
                statuses[code] = statuses.get(code, 0) + value
            elif metric == "http_req_failed":
                failed += int(_metric_value(data, metric))
                failure_samples += 1
    return {
        "durations": durations,
        "requests": requests,
        "failed": failed,
        "failure_samples": failure_samples,
        "dropped": dropped,
        "statuses": statuses,
    }


def process(request: dict[str, Any], artifacts_root: Path) -> dict[str, Any]:
    run = request.get("execution_result") or {}
    load = (request.get("experiment_spec") or {}).get("load") or {}
    slo = (request.get("campaign_spec") or {}).get("slo") or {}
    offered = float(load.get("rate_rps") or 0)
    seconds = float(load.get("duration_seconds") or 0)
    status = run.get("status")
    base = {"experiment_id": request.get("experiment_id"), "run_id": request.get("run_id"), "execution_status": status}
    remote = _remote_references(run)
    if remote:  # also on failed runs: the uploaded logs are what explains them
        base["artifacts"] = remote

    def invalid(issue: str) -> dict[str, Any]:
        return {
            **base,
            "quality": {"status": "INVALID", "issues": [issue], "retryable": status == "TIMED_OUT"},
            "slo_results": _slo_results(slo, {}, valid=False),
            "offered_rps": offered,
            "achieved_rps": None,
            "metrics": [],
        }

    if status != "SUCCEEDED":
        return invalid(f"run {status}")  # A successful cache cannot override the supplied execution status.

    raw = ((run.get("result") or {}).get("artifacts") or {}).get("raw_metrics")
    path = Path(raw).resolve() if raw else None
    if path is not None and not path.is_relative_to(artifacts_root.resolve()):
        path = None  # only read the Executor's own artifact store
    cache = path.with_name("evidence.json") if path is not None else None
    cached = cached_evidence(path) if path is not None else None
    if cached is not None:  # processed before: same answer (idempotent)
        if remote and "artifacts" not in cached:  # evidence cached before the references existed
            cached = {**cached, "artifacts": remote}
        return cached
    # No cache, or a damaged one: rebuild from the retained raw artifact.
    if path is not None and not path.is_file() and path.with_suffix(".json.gz").is_file():
        path = path.with_suffix(".json.gz")
    if status != "SUCCEEDED" or path is None or not path.is_file():
        issue = f"run {status}" if status != "SUCCEEDED" else "no k6 metrics file"
        return invalid(issue)

    if load.get("executor") == "per-vu-iterations":
        try:
            evidence = flow_evidence(request, read_flow(path), base)
        except (OSError, ValueError, EOFError, zlib.error) as exc:
            return invalid(f"cannot read k6 metrics ({type(exc).__name__})")
        _cache_and_compress(evidence, cache, path, request)
        return evidence

    try:
        m = read_measurement(path)
    except (OSError, ValueError, EOFError, zlib.error) as exc:
        # Do not cache, compress or remove damaged input. A later attempt may
        # receive a repaired artifact; the original also helps debugging.
        return invalid(f"cannot read k6 metrics ({type(exc).__name__})")
    count = m["requests"]
    achieved = count / seconds if seconds else None
    # k6 emits one duration and failure-rate sample per HTTP request. An absent
    # failure stream is not a stream of successful requests. Likewise, a subset
    # of latency samples must not stand in for the full measured population.
    complete_latency = count > 0 and len(m["durations"]) == count
    complete_errors = count > 0 and m["failure_samples"] == count
    observed = {
        "p95": _percentile(m["durations"], 0.95) if complete_latency else None,
        "p99": _percentile(m["durations"], 0.99) if complete_latency else None,
        "error_rate": (m["failed"] / count) if complete_errors else None,
    }
    issues = []
    if not count:
        quality = "INVALID"
        issues.append("no requests in the measurement phase")
    else:
        if not complete_latency:
            issues.append("missing or incomplete measurement latency samples")
        if not complete_errors:
            issues.append("missing or incomplete measurement error samples")
        if achieved is None:
            issues.append("measurement duration is unavailable")
        elif achieved < 0.9 * offered:
            issues.append(f"achieved {achieved:.1f} rps of {offered:g} offered ({m['dropped']} iterations dropped)")
        quality = "PARTIAL" if issues else "VALID"
    slo_results = _slo_results(slo, observed, valid=quality != "INVALID")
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
    _cache_and_compress(evidence, cache, path, request)
    return evidence


def _cache_and_compress(evidence: dict[str, Any], cache: Path, path: Path, request: dict[str, Any]) -> None:
    try:
        cache.write_text(json.dumps(evidence))
        if path.suffix == ".json":  # retain the raw data until compression completes successfully
            with path.open("rb") as source, gzip.open(path.with_suffix(".json.gz"), "wb") as target:
                shutil.copyfileobj(source, target)
            path.unlink()
    except OSError:
        # Caching/compression is bookkeeping: its failure does not change a
        # measurement's SLO outcome or prevent returning the computed evidence.
        log.warning("Could not cache or compress k6 evidence for run %s", request.get("run_id"))


# ---------- user flows (objective flow_verification) ----------

FLOW_METRICS = {"flow_journeys", "flow_journeys_completed", "flow_step_ok", "flow_step_fail", "flow_step_duration"}


def read_flow(path: Path) -> dict[str, Any]:
    """Totals of the flow script's custom metrics (see executor/k6/flow_script.py)."""
    journeys = completed = 0
    ok: dict[int, int] = {}
    failed: dict[int, dict[str, dict[str, Any]]] = {}  # step -> reason -> {count, sample}
    durations: dict[int, list[float]] = {}
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            point = json.loads(line)
            if not isinstance(point, dict):
                raise ValueError("k6 record must be an object")
            if point.get("type") != "Point" or point.get("metric") not in FLOW_METRICS:
                continue
            metric, data = point["metric"], point.get("data")
            if not isinstance(data, dict) or not isinstance(data.get("tags", {}), dict):
                raise ValueError("invalid k6 point data or tags")
            value, tags = _metric_value(data, metric), data.get("tags") or {}
            if metric == "flow_journeys":
                journeys += int(value)
            elif metric == "flow_journeys_completed":
                completed += int(value)
            else:
                step = int(tags.get("step", -1))
                if metric == "flow_step_ok":
                    ok[step] = ok.get(step, 0) + int(value)
                elif metric == "flow_step_duration":
                    durations.setdefault(step, []).append(float(value))
                else:
                    entry = failed.setdefault(step, {}).setdefault(str(tags.get("reason") or "unknown"),
                                                                   {"count": 0, "sample": None})
                    entry["count"] += int(value)
                    if entry["sample"] is None and tags.get("sample"):
                        entry["sample"] = str(tags["sample"])[:200]
    return {"journeys": journeys, "completed": completed, "ok": ok, "failed": failed, "durations": durations}


def flow_evidence(request: dict[str, Any], m: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """Did the journey complete, how often, and where it breaks. A run with no journeys is INVALID evidence."""
    flow = (request.get("campaign_spec") or {}).get("flow") or {}
    run = flow.get("run") or {}
    threshold = float(run.get("pass_threshold", 1.0))
    planned = int(run.get("users", 1)) * int(run.get("journeys_per_user", 1))
    journeys, completed = m["journeys"], m["completed"]
    rate = completed / journeys if journeys else None
    steps = []
    for i, step in enumerate(flow.get("steps") or []):
        fails = m["failed"].get(i, {})
        times = m["durations"].get(i, [])
        failures = sorted(({"reason": r, **v} for r, v in fails.items()), key=lambda f: -f["count"])
        steps.append({
            "index": i, "name": step.get("name"), "method": step.get("method"), "path": step.get("path"),
            "ok": m["ok"].get(i, 0), "failed": sum(f["count"] for f in failures), "failures": failures[:5],
            "p50_ms": _round(_percentile(times, 0.50)), "p95_ms": _round(_percentile(times, 0.95)),
        })
    first_failing = next((s for s in steps if s["failed"]), None)
    issues = []
    if not journeys:
        issues.append("no journeys ran")
    elif journeys < planned:
        issues.append(f"{journeys} of {planned} planned journeys ran before the time limit")
    quality = "INVALID" if not journeys else ("PARTIAL" if issues else "VALID")
    passed = rate is not None and rate >= threshold and quality != "INVALID"
    if rate is None:
        summary = "No journeys ran."
    elif first_failing is None:
        summary = f"All {completed} journeys completed."
    else:
        top = first_failing["failures"][0]
        where = f"step {first_failing['index'] + 1} ({first_failing['name']})"
        summary = (f"{completed}/{journeys} journeys completed. The journey breaks at {where}: "
                   f"{top['reason']} in {top['count']} journey(s).")
    return {
        **base,
        "quality": {"status": quality, "issues": issues},
        "slo_results": [],
        "offered_rps": None,
        "achieved_rps": None,
        "metrics": [],
        "requests": sum(s["ok"] + s["failed"] for s in steps),
        "flow": {
            "name": flow.get("name"), "journeys": journeys, "planned_journeys": planned, "completed": completed,
            "completion_rate": round(rate, 4) if rate is not None else None, "pass_threshold": threshold,
            "verdict": "PASS" if passed else "FAIL", "summary": summary, "steps": steps,
        },
    }


def _round(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None
