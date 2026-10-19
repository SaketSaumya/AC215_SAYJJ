"""Basic Result Processor placeholder: k6 raw points → evidence (atlas_harness.result_processor.k6)."""

import json
import gzip

import pytest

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


def _assert_not_evaluated(evidence):
    # Every configured SLO remains visible; unavailable data is never a PASS/FAIL.
    assert {r["slo"] for r in evidence["slo_results"]} == {"p95_latency_ms", "max_error_rate"}
    assert all(r["status"] == "NOT_EVALUATED" and r["observed"] is None for r in evidence["slo_results"])


@pytest.mark.parametrize("status", ["SUCCEEDED", "FAILED", "TIMED_OUT", "CANCELLED"])
def test_missing_artifact_returns_invalid_evidence_with_explicit_slos(tmp_path, status):
    evidence = process(_request(tmp_path / "missing.json", status=status), tmp_path)
    assert evidence["execution_status"] == status
    assert evidence["quality"]["status"] == "INVALID"
    assert evidence["quality"]["issues"]
    assert evidence["quality"]["retryable"] is (status == "TIMED_OUT")
    _assert_not_evaluated(evidence)


@pytest.mark.parametrize("damage", ['{"type":', '{"type": "Point",', "[]", '{"type":"Point","data":[]}'])
def test_malformed_or_truncated_file_does_not_publish_partial_statistics(tmp_path, damage):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 100)
    # Even a valid prefix must not hide a truncated final record.
    with metrics.open("a") as stream:
        stream.write(damage + "\n")
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    assert evidence["metrics"] == []
    _assert_not_evaluated(evidence)
    assert metrics.exists() and not (tmp_path / "evidence.json").exists()
    assert not (tmp_path / "metrics.json.gz").exists()
    # Errors are not cached: a corrected artifact can be processed on retry.
    _write_points(metrics, [20.0] * 100)
    assert process(_request(metrics), tmp_path)["quality"]["status"] == "VALID"


@pytest.mark.parametrize("content", [b"not gzip", gzip.compress(b'{"type":'), gzip.compress(b"{}")[:-5], b"\xff\xfe"])
def test_unreadable_compressed_or_encoded_artifact_returns_invalid(tmp_path, content):
    metrics = tmp_path / "metrics.json.gz"
    metrics.write_bytes(content)
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    _assert_not_evaluated(evidence)
    assert metrics.read_bytes() == content


@pytest.mark.parametrize("missing", ["http_req_duration", "http_req_failed", "http_reqs"])
def test_missing_metric_is_unknown_instead_of_zero_or_success(tmp_path, missing):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 100)
    points = [json.loads(line) for line in metrics.read_text().splitlines()]
    metrics.write_text("\n".join(json.dumps(p) for p in points if p["metric"] != missing))
    evidence = process(_request(metrics), tmp_path)
    results = {r["slo"]: r for r in evidence["slo_results"]}
    if missing == "http_reqs":
        assert evidence["quality"]["status"] == "INVALID"
        _assert_not_evaluated(evidence)
    else:
        assert evidence["quality"]["status"] == "PARTIAL"
        unknown = "p95_latency_ms" if missing == "http_req_duration" else "max_error_rate"
        known = "max_error_rate" if missing == "http_req_duration" else "p95_latency_ms"
        assert results[unknown]["status"] == "NOT_EVALUATED" and results[unknown]["observed"] is None
        assert results[known]["status"] == "PASS"
        assert evidence["achieved_rps"] == 10


@pytest.mark.parametrize("metric", ["http_req_duration", "http_req_failed"])
def test_incomplete_sample_population_is_not_used_for_slo(tmp_path, metric):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 100)
    points = [json.loads(line) for line in metrics.read_text().splitlines()]
    index = next(
        i for i, p in enumerate(points) if p["metric"] == metric and p["data"]["tags"]["phase"] == "measurement"
    )
    del points[index]  # 99 samples cannot represent all 100 measured requests.
    metrics.write_text("\n".join(json.dumps(p) for p in points))
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "PARTIAL"
    unknown = "p95_latency_ms" if metric == "http_req_duration" else "max_error_rate"
    result = next(r for r in evidence["slo_results"] if r["slo"] == unknown)
    assert result["status"] == "NOT_EVALUATED" and result["observed"] is None


@pytest.mark.parametrize("value", [None, "bad", -1, float("nan"), float("inf"), True])
def test_invalid_sample_values_return_invalid_evidence(tmp_path, value):
    metrics = tmp_path / "metrics.json"
    metrics.write_text(
        json.dumps(
            {
                "type": "Point",
                "metric": "http_req_duration",
                "data": {"value": value, "tags": {"phase": "measurement"}},
            }
        )
    )
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    _assert_not_evaluated(evidence)


def test_warmup_only_does_not_count_as_measured_evidence(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [], warmup_ms=[1.0] * 100)
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    _assert_not_evaluated(evidence)


def test_complete_error_samples_with_zero_failures_still_pass(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [300.0] * 100, failed=0)
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "VALID"
    results = {r["slo"]: r for r in evidence["slo_results"]}
    assert results["p95_latency_ms"]["status"] == "PASS"  # Equality is allowed by this SLO.
    assert results["max_error_rate"]["observed"] == 0 and results["max_error_rate"]["status"] == "PASS"


def test_artifact_read_error_returns_evidence_instead_of_raising(tmp_path, monkeypatch):
    import builtins

    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 100)
    original_open = builtins.open

    def unreadable(path, *args, **kwargs):
        if path == metrics:
            raise PermissionError("test artifact cannot be read")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", unreadable)
    evidence = process(_request(metrics), tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    _assert_not_evaluated(evidence)


def test_corrupt_cache_is_rebuilt_from_compressed_metrics(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 100)
    first = process(_request(metrics), tmp_path)
    (tmp_path / "evidence.json").write_text('{"quality":')
    assert process(_request(metrics), tmp_path) == first


def test_failed_execution_does_not_reuse_successful_cache(tmp_path):
    metrics = tmp_path / "metrics.json"
    _write_points(metrics, [20.0] * 100)
    assert process(_request(metrics), tmp_path)["quality"]["status"] == "VALID"
    evidence = process(_request(metrics, status="FAILED"), tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    _assert_not_evaluated(evidence)
