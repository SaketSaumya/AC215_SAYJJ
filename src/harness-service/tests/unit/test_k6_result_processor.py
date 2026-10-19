"""Basic Result Processor placeholder: k6 raw points → evidence (atlas_harness.result_processor.k6)."""

import json

from atlas_harness.result_processor.k6 import process


def _write_points(path, measurement_ms, failed=0, warmup_ms=(5000.0,)):
    lines = []
    for phase, values in (("warmup", warmup_ms), ("measurement", measurement_ms)):
        for i, value in enumerate(values):
            tags = {"phase": phase}
            lines.append({"type": "Point", "metric": "http_req_duration", "data": {"value": value, "tags": tags}})
            lines.append({"type": "Point", "metric": "http_reqs", "data": {"value": 1, "tags": tags}})
            bad = 1 if phase == "measurement" and i < failed else 0
            lines.append({"type": "Point", "metric": "http_req_failed", "data": {"value": bad, "tags": tags}})
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n")


def _request(path, rate=10, seconds=10, status="SUCCEEDED"):
    return {
        "experiment_id": "e1",
        "run_id": "r1",
        "execution_result": {"status": status, "result": {"artifacts": {"raw_metrics": str(path)}}},
        "experiment_spec": {"load": {"rate_rps": rate, "duration_seconds": seconds}},
        "campaign_spec": {"slo": {"p95_latency_ms": 300, "max_error_rate": 0.01}},
    }


def test_measurement_phase_only_and_slo_verdicts(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [10.0] * 95 + [400.0] * 5, failed=2)  # warm-up outlier must not count
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "VALID" and evidence["achieved_rps"] == 10
    p95 = next(r for r in evidence["slo_results"] if r["slo"] == "p95_latency_ms")
    errors = next(r for r in evidence["slo_results"] if r["slo"] == "max_error_rate")
    assert p95["observed"] == 10.0 and p95["status"] == "PASS"
    assert errors["observed"] == 0.02 and errors["status"] == "FAIL"


def test_results_are_cached_and_raw_points_compressed(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 50)
    first = process(_request(metrics), tmp_path)
    assert not metrics.exists() and (tmp_path / "metrics.json.gz").exists()
    assert process(_request(metrics), tmp_path) == first  # retried call: same evidence


def test_shortfall_is_partial_and_failed_runs_are_invalid(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 50)
    assert process(_request(metrics, rate=10, seconds=10), tmp_path)["quality"]["status"] == "PARTIAL"  # 5 of 10 rps
    (tmp_path / "run2").mkdir()  # every run has its own folder (and evidence cache)
    failed = process(_request(tmp_path / "run2" / "missing.json", status="TIMED_OUT"), tmp_path)
    assert failed["quality"]["status"] == "INVALID" and failed["quality"]["retryable"] is True


def test_paths_outside_the_artifact_store_are_not_read(tmp_path):
    outside = tmp_path / "elsewhere" / "metrics.json"
    outside.parent.mkdir()
    _write_points(outside, [10.0] * 10)
    assert process(_request(outside), tmp_path / "store")["quality"]["status"] == "INVALID"


def test_status_codes_of_the_measurement_phase(tmp_path):
    metrics = tmp_path / "metrics.json"
    lines = [
        {"type": "Point", "metric": "http_reqs", "data": {"value": 1, "tags": {"phase": "warmup", "status": "500"}}}
    ]
    for status in ["404"] * 9 + ["200"]:
        tags = {"phase": "measurement", "status": status}
        lines.append({"type": "Point", "metric": "http_reqs", "data": {"value": 1, "tags": tags}})
        lines.append({"type": "Point", "metric": "http_req_duration", "data": {"value": 1.5, "tags": tags}})
    metrics.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    assert process(_request(metrics, rate=1, seconds=10), tmp_path)["status_codes"] == {"200": 1, "404": 9}
