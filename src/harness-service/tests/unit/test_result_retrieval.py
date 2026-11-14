"""Result Processor fed from the artifact bucket: fetch the raw k6 metrics when the local copy is gone.

`fixtures/cloud_run/metrics.json.gz` is the raw output of the campaign verified on GKE on 2026-11-13
(docs/ms3/cloud-rollout-verification.md): 10 requests per second for 10 s after a 5 s warm-up.
"""

import asyncio
import json
from pathlib import Path

import pytest

from atlas_harness.result_processor.k6 import process
from atlas_harness.result_processor.retrieval import ArtifactUnavailable, ensure_raw_metrics, object_name

CLOUD_RUN = Path(__file__).parents[1] / "fixtures" / "cloud_run" / "metrics.json.gz"
BUCKET, PREFIX = "atlas-artifacts", "campaigns"
RUN_PREFIX = "campaigns/campaign-1/runs/run-1/0123abcd"
RAW_URI = f"gs://{BUCKET}/{RUN_PREFIX}/metrics.json.gz"
REMOTE = {
    "script": None,
    "summary": f"gs://{BUCKET}/{RUN_PREFIX}/summary.json",
    "raw_metrics": RAW_URI,
    "stdout": f"gs://{BUCKET}/{RUN_PREFIX}/stdout.log",
    "stderr": None,
}


class Bucket:
    """In-memory object store with the Executor's download contract; counts what was fetched."""

    def __init__(self, objects=None, fail=False):
        self.objects, self.fail, self.downloads = dict(objects or {}), fail, []

    async def download(self, name, destination: Path):
        self.downloads.append(name)
        if self.fail:
            raise OSError("bucket unreachable")
        if name not in self.objects:
            return False
        destination.write_bytes(self.objects[name])
        return True


def _request(local, status="SUCCEEDED", remote=REMOTE):
    result = {"exit_code": 0, "artifacts": {"raw_metrics": str(local) if local else None}}
    if remote is not None:
        result["remote_artifacts"] = remote
    return {
        "experiment_id": "e1",
        "run_id": "run-1",
        "execution_result": {"status": status, "result": result},
        "experiment_spec": {"load": {"rate_rps": 10, "duration_seconds": 10}},
        "campaign_spec": {"slo": {"p95_latency_ms": 300, "max_error_rate": 0.01}},
    }


def _ensure(request, root, store):
    return asyncio.run(ensure_raw_metrics(request, root, store, BUCKET, PREFIX))


def _cloud_bucket():
    return Bucket({f"{RUN_PREFIX}/metrics.json.gz": CLOUD_RUN.read_bytes()})


def test_missing_local_copy_is_fetched_and_gives_the_verified_cloud_result(tmp_path):
    local = tmp_path / "executor" / "runs" / "abc" / "metrics.json.gz"  # the run folder no longer exists
    bucket = _cloud_bucket()
    request = _ensure(_request(local), tmp_path, bucket)

    assert bucket.downloads == [f"{RUN_PREFIX}/metrics.json.gz"] and local.read_bytes() == CLOUD_RUN.read_bytes()
    evidence = process(request, tmp_path)
    # The numbers recorded for this run on the cluster.
    assert evidence["quality"] == {"status": "VALID", "issues": []}
    assert evidence["requests"] == 100 and evidence["status_codes"] == {"200": 100}
    assert evidence["achieved_rps"] == 10 and evidence["offered_rps"] == 10
    observed = {r["slo"]: (r["observed"], r["status"]) for r in evidence["slo_results"]}
    assert observed == {"p95_latency_ms": (0.9701, "PASS"), "max_error_rate": (0.0, "PASS")}
    # The evidence names the durable copies, not the harness's working files.
    assert evidence["artifacts"] == {k: v for k, v in REMOTE.items() if v}

    # A repeated call is answered from the cache: nothing is fetched again.
    assert process(_ensure(_request(local), tmp_path, bucket), tmp_path) == evidence
    assert len(bucket.downloads) == 1


def test_existing_local_copy_is_used_without_touching_the_bucket(tmp_path):
    local = tmp_path / "metrics.json.gz"
    local.write_bytes(CLOUD_RUN.read_bytes())
    bucket = Bucket(fail=True)
    request = _request(local)
    assert _ensure(request, tmp_path, bucket) is request and bucket.downloads == []
    assert process(request, tmp_path)["quality"]["status"] == "VALID"


def test_object_missing_from_the_bucket_is_invalid_evidence_not_an_error(tmp_path):
    local = tmp_path / "runs" / "abc" / "metrics.json.gz"
    request = _ensure(_request(local), tmp_path, Bucket())
    evidence = process(request, tmp_path)
    assert evidence["quality"]["status"] == "INVALID" and evidence["quality"]["issues"] == ["no k6 metrics file"]
    assert [r["status"] for r in evidence["slo_results"]] == ["NOT_EVALUATED", "NOT_EVALUATED"]
    assert evidence["artifacts"]["raw_metrics"] == RAW_URI  # still says where the data was expected


def test_storage_failure_is_raised_for_a_retry_and_leaves_nothing_behind(tmp_path):
    local = tmp_path / "runs" / "abc" / "metrics.json.gz"
    with pytest.raises(ArtifactUnavailable, match="OSError"):
        _ensure(_request(local), tmp_path, Bucket(fail=True))
    assert not local.exists() and not local.with_name("evidence.json").exists()


@pytest.mark.parametrize("uri", [
    f"gs://other-bucket/{RUN_PREFIX}/metrics.json.gz",          # another bucket
    f"gs://{BUCKET}/smoke/k8s-runtime-check/metrics.json.gz",   # outside the prefix
    f"gs://{BUCKET}/campaigns/../secrets/metrics.json.gz",      # path traversal
    f"gs://{BUCKET}/campaigns//metrics.json.gz",                # empty segment
    f"gs://{BUCKET}/{RUN_PREFIX}/summary.json",                 # not the raw metrics
    f"gs://{BUCKET}/campaigns",                                 # the prefix itself
    f"https://storage.googleapis.com/{BUCKET}/{RUN_PREFIX}/metrics.json.gz",
    "/etc/passwd", "", None, 7,
])
def test_references_outside_this_bucket_and_prefix_are_never_followed(tmp_path, uri):
    assert object_name(uri, BUCKET, PREFIX) is None
    bucket = Bucket()
    request = _request(tmp_path / "gone" / "metrics.json.gz", remote={**REMOTE, "raw_metrics": uri})
    assert _ensure(request, tmp_path, bucket) is request and bucket.downloads == []


def test_accepted_reference_and_prefix_forms():
    assert object_name(RAW_URI, BUCKET, PREFIX) == f"{RUN_PREFIX}/metrics.json.gz"
    assert object_name(RAW_URI, BUCKET, "/campaigns/") == f"{RUN_PREFIX}/metrics.json.gz"
    assert object_name(f"gs://{BUCKET}/a/metrics.json.gz", BUCKET, "") == "a/metrics.json.gz"  # no prefix configured
    assert object_name(f"gs://{BUCKET}/campaigns-old/x/metrics.json.gz", BUCKET, PREFIX) is None  # whole segments


def test_recorded_path_from_another_runtime_directory_is_not_written_to(tmp_path):
    root, elsewhere = tmp_path / "runtime", tmp_path / "old-runtime" / "runs" / "abc" / "metrics.json.gz"
    root.mkdir()
    request = _ensure(_request(elsewhere), root, _cloud_bucket())
    fetched = Path(request["execution_result"]["result"]["artifacts"]["raw_metrics"])
    assert fetched.is_file() and fetched.is_relative_to(root / "result-processor") and not elsewhere.exists()
    assert process(request, root)["quality"]["status"] == "VALID"


@pytest.mark.parametrize("status", ["FAILED", "TIMED_OUT", "CANCELLED"])
def test_unsuccessful_runs_are_not_fetched_but_keep_their_log_references(tmp_path, status):
    bucket = _cloud_bucket()
    request = _request(tmp_path / "gone" / "metrics.json.gz", status=status)
    assert _ensure(request, tmp_path, bucket) is request and bucket.downloads == []
    evidence = process(request, tmp_path)
    assert evidence["quality"]["status"] == "INVALID"
    assert evidence["artifacts"]["stdout"] == REMOTE["stdout"]


def test_local_runs_without_a_bucket_are_unchanged(tmp_path):
    request = _request(tmp_path / "gone" / "metrics.json", remote=None)
    assert _ensure(request, tmp_path, None) is request  # Docker backend: no store
    assert _ensure(request, tmp_path, Bucket()) is request  # no remote reference: nothing to fetch
    assert "artifacts" not in process(request, tmp_path)


def test_evidence_cached_before_references_existed_gains_them(tmp_path):
    local = tmp_path / "metrics.json.gz"
    local.write_bytes(CLOUD_RUN.read_bytes())
    first = process(_request(local, remote=None), tmp_path)
    assert "artifacts" not in first and "artifacts" not in json.loads((tmp_path / "evidence.json").read_text())
    again = process(_request(local), tmp_path)
    assert again == {**first, "artifacts": {k: v for k, v in REMOTE.items() if v}}


def test_non_gs_values_in_remote_artifacts_are_not_reported(tmp_path):
    remote = {"raw_metrics": "/var/lib/secret", "summary": 3, "stdout": REMOTE["stdout"]}
    evidence = process(_request(None, status="FAILED", remote=remote), tmp_path)
    assert evidence["artifacts"] == {"stdout": REMOTE["stdout"]}


@pytest.mark.parametrize("damaged", ["{truncated", "", "[]", '{"quality": "VALID"}', '{"experiment_id": "e1"}'])
def test_damaged_cache_does_not_hide_the_bucket_copy(tmp_path, damaged):
    """The Processor discards a cache it cannot reuse and then needs the raw file, so retrieval must fetch it."""
    local = tmp_path / "executor" / "runs" / "abc" / "metrics.json.gz"
    local.parent.mkdir(parents=True)
    cache = local.with_name("evidence.json")
    cache.write_text(damaged)
    bucket = _cloud_bucket()

    evidence = process(_ensure(_request(local), tmp_path, bucket), tmp_path)
    assert len(bucket.downloads) == 1 and local.is_file()
    assert evidence["quality"] == {"status": "VALID", "issues": []} and evidence["requests"] == 100
    assert json.loads(cache.read_text()) == evidence  # the damaged cache was replaced


def test_reusable_cache_answers_without_the_raw_file_or_the_bucket(tmp_path):
    local = tmp_path / "executor" / "runs" / "abc" / "metrics.json.gz"
    first = process(_ensure(_request(local), tmp_path, _cloud_bucket()), tmp_path)
    local.unlink()  # only evidence.json is left in the run folder

    unreachable = Bucket(fail=True)
    request = _request(local)
    assert _ensure(request, tmp_path, unreachable) is request and unreachable.downloads == []
    assert process(request, tmp_path) == first


def test_copy_fetched_for_a_foreign_path_is_reused_on_the_next_call(tmp_path):
    root, elsewhere = tmp_path / "runtime", tmp_path / "old-runtime" / "runs" / "abc" / "metrics.json.gz"
    root.mkdir()
    bucket = _cloud_bucket()
    first = process(_ensure(_request(elsewhere), root, bucket), root)
    again = _ensure(_request(elsewhere), root, bucket)
    assert len(bucket.downloads) == 1  # the second call found the earlier download
    assert process(again, root) == first and first["quality"]["status"] == "VALID"
