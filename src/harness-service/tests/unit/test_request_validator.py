import io
import socket
import stat
import tarfile
import threading
import time
import zipfile
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from atlas_contracts.request import IssueCode, ValidationStatus
from atlas_harness.request_validator.validator import HttpProbe, PlatformLimits, RequestValidator


def make_spec(max_experiments=10, max_cost_usd=5, duration_sec=300, **overrides):
    # 10 experiments x 300 s x $0.001/s = $3 by default
    spec = {
        "target": {"type": "docker_image", "image": "remi/shop:1.0", "port": 8080},
        "objective": {"type": "capacity_estimation"},
        "slo": {"p99_latency_ms": 200},
        "workload": {"method": "POST", "path": "/order", "body": {"item_id": 1}},
        "constraints": {
            "budget": {"max_experiments": max_experiments, "max_total_runtime_sec": 3600,
                       "max_cost_usd": max_cost_usd},
            "execution": {"max_rps": 5000, "max_concurrency": 500, "max_experiment_duration_sec": duration_sec},
        },
    }
    spec.update(overrides)
    return spec


def codes(result):
    return {i.code for i in result.issues}


def fields(result):
    return {i.field for i in result.issues}


def test_valid_image_spec_is_accepted():
    r = RequestValidator().validate("r1", "u1", [make_spec()], 5)
    assert r.status is ValidationStatus.ACCEPTED
    assert len(r.specs) == 1 and r.issues == []


def test_bad_schema_is_blocked():
    r = RequestValidator().validate("r1", "u1", [make_spec(objective={"type": "make_it_fast"})], 5)
    assert r.status is ValidationStatus.BLOCKED
    assert codes(r) == {IssueCode.SCHEMA_INVALID}
    assert all(f.startswith("specs[0].") for f in fields(r))


def test_capacity_without_slo_is_blocked():
    r = RequestValidator().validate("r1", "u1", [make_spec(slo={})], 5)
    assert r.status is ValidationStatus.BLOCKED
    assert IssueCode.SLO_REQUIRED in codes(r)


def test_git_repo_is_rejected():
    r = RequestValidator().validate("r1", "u1", [make_spec(target={"type": "git_repo"})], 5)
    assert r.status is ValidationStatus.REJECTED
    assert IssueCode.TARGET_UNSUPPORTED in codes(r)


def git_target(url="https://github.com/org/app", **extra):
    return {"type": "docker_image", "git": {"url": url, "ref": "main"}, "port": 8080, **extra}


def test_git_source_on_a_public_host_is_accepted():
    r = RequestValidator().validate("r1", "u1", [make_spec(target=git_target())], 5)
    assert r.status is ValidationStatus.ACCEPTED, r.issues
    assert r.specs[0].target.git.ref == "main"


@pytest.mark.parametrize("url", ["https://localhost/app", "https://10.0.0.5/app", "https://harness/app",
                                 "https://metadata.google.internal/app", "https://[::1]/app"])
def test_git_source_on_a_private_host_is_rejected(url):
    r = RequestValidator().validate("r1", "u1", [make_spec(target=git_target(url))], 5)
    assert r.status in (ValidationStatus.REJECTED, ValidationStatus.BLOCKED)
    assert r.status is ValidationStatus.REJECTED or IssueCode.SCHEMA_INVALID in codes(r)


@pytest.mark.parametrize("url", ["https://127.0.0.1.nip.io/repo", "https://service.svc.cluster.local./repo",
                                 "https://github.com./org/app", "https://github.com.evil.io/org/app",
                                 "https://git.example.edu/org/app"])
def test_git_source_off_the_host_allowlist_is_rejected(url):
    r = RequestValidator().validate("r1", "u1", [make_spec(target=git_target(url))], 5)
    assert r.status is ValidationStatus.REJECTED and IssueCode.NOT_AUTHORIZED in codes(r)
    assert "github.com" in r.issues[0].message


def test_an_administrator_can_allow_another_git_host():
    limits = PlatformLimits(git_hosts=("git.example.edu",))
    r = RequestValidator(limits=limits).validate(
        "r1", "u1", [make_spec(target=git_target("https://git.example.edu/a/b"))], 5)
    assert r.status is ValidationStatus.ACCEPTED, r.issues
    r = RequestValidator(limits=limits).validate("r1", "u1", [make_spec(target=git_target())], 5)
    assert r.status is ValidationStatus.REJECTED


@pytest.mark.parametrize("git", [{"url": "http://github.com/org/app"}, {"url": "git@github.com:org/app.git"},
                                 {"url": "https://user:token@github.com/org/app"},
                                 {"url": "https://github.com/org/app", "ref": "--upload-pack=x"},
                                 {"url": "https://github.com/org/../app"}])
def test_git_source_with_an_unsafe_url_or_ref_is_invalid(git):
    r = RequestValidator().validate("r1", "u1", [make_spec(target={"type": "docker_image", "git": git, "port": 1})], 5)
    assert r.status is ValidationStatus.BLOCKED and IssueCode.SCHEMA_INVALID in codes(r)


def test_git_source_with_an_image_is_ambiguous():
    r = RequestValidator().validate("r1", "u1", [make_spec(target=git_target(image="remi/shop:1.0"))], 5)
    assert r.status is ValidationStatus.BLOCKED and IssueCode.CONFLICTING_CONSTRAINTS in codes(r)


def test_image_owned_by_someone_else_is_rejected():
    class NobodyOwnsIt:
        def owns(self, user_id, image):
            return False

    r = RequestValidator(ownership=NobodyOwnsIt()).validate("r1", "u1", [make_spec()], 5)
    assert r.status is ValidationStatus.REJECTED
    assert IssueCode.NOT_AUTHORIZED in codes(r)


def test_endpoint_must_be_sample_service():
    ok = make_spec(target={"type": "endpoint", "url": "http://quickpizza:3333"})
    bad = make_spec(target={"type": "endpoint", "url": "https://someone-else.com"})
    v = RequestValidator()
    assert v.validate("r1", "u1", [ok], 5).status is ValidationStatus.ACCEPTED
    assert v.validate("r2", "u1", [bad], 5).status is ValidationStatus.REJECTED


def test_all_failures_are_reported():
    spec = make_spec(slo={})
    spec["constraints"]["execution"]["max_rps"] = 999_999
    spec["constraints"]["execution"]["max_experiment_duration_sec"] = 7200
    r = RequestValidator(limits=PlatformLimits(max_experiment_duration_sec=10_000)).validate("r1", "u1", [spec], 5)
    assert {IssueCode.SLO_REQUIRED, IssueCode.LIMIT_EXCEEDS_PLATFORM,
            IssueCode.CONFLICTING_CONSTRAINTS, IssueCode.BUDGET_INFEASIBLE} <= codes(r)


def test_unreachable_endpoint_is_blocked_and_probe_skipped_when_unauthorized():
    calls = []

    def failing_probe(spec):
        calls.append(spec)
        return "health check timed out"

    sample = make_spec(target={"type": "endpoint", "url": "http://quickpizza:3333"})
    r = RequestValidator(probe=failing_probe).validate("r1", "u1", [sample], 5)
    assert r.status is ValidationStatus.BLOCKED
    assert codes(r) == {IssueCode.UNREACHABLE}

    calls.clear()
    other = make_spec(target={"type": "endpoint", "url": "https://someone-else.com"})
    RequestValidator(probe=failing_probe).validate("r2", "u1", [other], 5)
    assert calls == []  # never touch the network for an unauthorized target


def test_docker_image_is_not_probed():
    # Nothing is running before provisioning; the Provisioning Worker checks readiness.
    calls = []
    r = RequestValidator(probe=lambda spec: calls.append(spec) or "down").validate("r1", "u1", [make_spec()], 5)
    assert r.status is ValidationStatus.ACCEPTED
    assert calls == []


# ----- cost per second -----

def test_campaign_cost_is_charged_per_second():
    # 10 x 300 s x $0.001 = $3 > $1
    r = RequestValidator().validate("r1", "u1", [make_spec(max_cost_usd=1)], 1)
    assert r.status is ValidationStatus.BLOCKED
    assert fields(r) == {"specs[0].constraints.budget.max_cost_usd"}


def test_cost_exactly_at_budget_fits_despite_float_rounding():
    # 7 x 100 s x $0.001 is 0.7000000000000001 in floating point
    spec = make_spec(max_experiments=7, max_cost_usd=0.7, duration_sec=100)
    assert RequestValidator().validate("r1", "u1", [spec], 0.7).status is ValidationStatus.ACCEPTED


# ----- several campaigns -----

def test_several_campaigns_on_one_target_are_accepted():
    specs = [
        make_spec(max_experiments=5, max_cost_usd=2.5),
        make_spec(max_experiments=5, max_cost_usd=2.5, objective={"type": "performance_characterization"},
                  workload={"method": "GET", "path": "/", "target_rps": 100}),
    ]
    r = RequestValidator().validate("r1", "u1", specs, 5)
    assert r.status is ValidationStatus.ACCEPTED
    assert len(r.specs) == 2


def test_issue_field_names_the_campaign():
    r = RequestValidator().validate("r1", "u1", [make_spec(max_cost_usd=2.5, max_experiments=5),
                                                 make_spec(max_cost_usd=2.5, max_experiments=5, slo={})], 5)
    assert fields(r) == {"specs[1].slo"}


def test_campaigns_must_share_the_target():
    other = make_spec(max_cost_usd=2.5, max_experiments=5, target={
                      "type": "docker_image", "image": "remi/other:1.0", "port": 8080})
    r = RequestValidator().validate("r1", "u1", [make_spec(max_cost_usd=2.5, max_experiments=5), other], 5)
    assert r.status is ValidationStatus.BLOCKED
    assert IssueCode.TARGET_MISMATCH in codes(r)
    assert "specs[1].target" in fields(r)


def test_mismatched_targets_are_each_checked_in_the_same_round():
    repo = make_spec(max_cost_usd=2.5, max_experiments=5, target={"type": "git_repo"})
    r = RequestValidator().validate("r1", "u1", [make_spec(max_cost_usd=2.5, max_experiments=5), repo], 5)
    assert r.status is ValidationStatus.REJECTED
    assert {IssueCode.TARGET_MISMATCH, IssueCode.TARGET_UNSUPPORTED} <= codes(r)
    assert "specs[1].target.type" in fields(r)


def test_each_distinct_target_is_checked_once():
    class NobodyOwnsIt:
        def owns(self, user_id, image):
            return False

    mine = make_spec(max_cost_usd=1, max_experiments=3)
    other = make_spec(max_cost_usd=1, max_experiments=3,
                      target={"type": "docker_image", "image": "remi/other:1.0", "port": 8080})
    r = RequestValidator(ownership=NobodyOwnsIt()).validate("r1", "u1", [mine, other, mine], 3)
    unauthorized = [i.field for i in r.issues if i.code is IssueCode.NOT_AUTHORIZED]
    assert unauthorized == ["specs[0].target.image", "specs[1].target.image"]


def test_campaign_budgets_must_fit_the_total():
    r = RequestValidator().validate("r1", "u1", [make_spec(), make_spec()], 5)  # $5 + $5 > $5
    assert r.status is ValidationStatus.BLOCKED
    assert "total_budget_usd" in fields(r)


def test_even_split_of_the_total_fits_despite_float_rounding():
    # three times 0.92 / 3 adds up to 0.9200000000000002 in floating point
    specs = [make_spec(max_experiments=1, max_cost_usd=0.92 / 3) for _ in range(3)]
    assert RequestValidator().validate("r1", "u1", specs, 0.92).status is ValidationStatus.ACCEPTED


def test_at_most_five_campaigns():
    specs = [make_spec(max_experiments=1, max_cost_usd=1) for _ in range(6)]
    r = RequestValidator().validate("r1", "u1", specs, 6)
    assert r.status is ValidationStatus.BLOCKED
    assert IssueCode.LIMIT_EXCEEDS_PLATFORM in codes(r)
    assert "specs" in fields(r)


def test_at_least_one_campaign():
    r = RequestValidator().validate("r1", "u1", [], 5)
    assert r.status is ValidationStatus.BLOCKED
    assert codes(r) == {IssueCode.MISSING_FIELD}


def test_target_rps_above_the_platform_limit_is_reported_on_target_rps():
    # max_rps equal to target_rps is what the agent's default produces: report it once, on target_rps.
    spec = make_spec(objective={"type": "performance_characterization"},
                     workload={"method": "GET", "path": "/", "target_rps": 100_000})
    spec["constraints"]["execution"]["max_rps"] = 100_000
    r = RequestValidator().validate("r1", "u1", [spec], 5)
    assert [(i.field, i.code) for i in r.issues] == [("specs[0].workload.target_rps", IssueCode.LIMIT_EXCEEDS_PLATFORM)]


def test_a_max_rps_the_user_set_above_the_limit_is_still_reported():
    spec = make_spec(objective={"type": "performance_characterization"},
                     workload={"method": "GET", "path": "/", "target_rps": 15_000})
    spec["constraints"]["execution"]["max_rps"] = 20_000
    r = RequestValidator().validate("r1", "u1", [spec], 5)
    assert fields(r) == {"specs[0].workload.target_rps", "specs[0].constraints.execution.max_rps"}


# ----- real health check against a throwaway local server (no QuickPizza, no Docker) -----

class _Handler(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self):
        _Handler.hits.append(self.path)
        if self.path == "/slow":
            time.sleep(1.5)
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()
            return
        self.send_response(500 if self.path == "/fail" else 200)
        self.end_headers()

    def log_message(self, *args):  # keep test output quiet
        pass


@contextmanager
def local_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    _Handler.hits = []
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def endpoint_spec(url, health_path=None):
    target = {"type": "endpoint", "url": url, **({"health_path": health_path} if health_path else {})}
    return make_spec(target=target)


def probe_once(url, health_path=None, sample=None):
    validator = RequestValidator(limits=PlatformLimits(sample_endpoints=(sample or url,)),
                                 probe=HttpProbe(timeout_sec=0.5))
    return validator.validate("r1", "u1", [endpoint_spec(url, health_path)], 5)


def test_healthy_endpoint_is_accepted_and_the_health_path_is_used():
    with local_server() as url:
        r = probe_once(url, "/ready")
        assert r.status is ValidationStatus.ACCEPTED
        assert _Handler.hits == ["/ready"]


def test_health_path_defaults_to_root():
    with local_server() as url:
        probe_once(url)
        assert _Handler.hits == ["/"]


def test_a_redirect_is_healthy_and_never_followed():
    with local_server() as url:
        r = probe_once(url, "/redirect")
        assert r.status is ValidationStatus.ACCEPTED
        assert _Handler.hits == ["/redirect"]


def test_probe_keeps_a_health_path_on_the_endpoints_origin():
    from atlas_contracts.campaign import CampaignSpec
    with local_server() as url:
        spec = CampaignSpec.model_validate(endpoint_spec(url))
        target = spec.target.model_copy(update={"health_path": "@127.0.0.1:9/private"})  # past the contract check
        assert HttpProbe(timeout_sec=0.5)(spec.model_copy(update={"target": target})) is None
        assert _Handler.hits == ["/@127.0.0.1:9/private"]  # sent to this server, as a path


@pytest.mark.parametrize("health_path", ["/fail", "/slow"], ids=["http-500", "timeout"])
def test_failing_or_slow_endpoint_is_unreachable(health_path):
    with local_server() as url:
        r = probe_once(url, health_path)
        assert r.status is ValidationStatus.BLOCKED
        assert codes(r) == {IssueCode.UNREACHABLE}


def test_endpoint_that_refuses_connections_is_unreachable():
    with socket.socket() as s:  # a port nobody listens on
        s.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{s.getsockname()[1]}"
    r = probe_once(url)
    assert r.status is ValidationStatus.BLOCKED
    assert codes(r) == {IssueCode.UNREACHABLE}


def test_real_probe_never_connects_to_an_unauthorized_endpoint():
    with local_server() as url:
        r = probe_once(url, sample="http://quickpizza:3333")  # this server is not the sample service
        assert r.status is ValidationStatus.REJECTED
        assert _Handler.hits == []


def test_sample_endpoints_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("ATLAS_SAMPLE_ENDPOINTS", "http://localhost:3333, http://other:1")
    assert PlatformLimits().sample_endpoints == ("http://localhost:3333", "http://other:1")
    local = make_spec(target={"type": "endpoint", "url": "http://localhost:3333"})
    assert RequestValidator().validate("r1", "u1", [local], 5).status is ValidationStatus.ACCEPTED

    monkeypatch.delenv("ATLAS_SAMPLE_ENDPOINTS")
    assert PlatformLimits().sample_endpoints == ("http://quickpizza:3333",)


def test_allowed_endpoints_setting_wins_and_matching_ignores_case_and_slash(monkeypatch):
    monkeypatch.setenv("ATLAS_SAMPLE_ENDPOINTS", "http://old:1")
    monkeypatch.setenv("ATLAS_ALLOWED_ENDPOINTS", "https://API.example.com/")
    spec = make_spec(target={"type": "endpoint", "url": "https://api.example.com"})
    assert RequestValidator().validate("r1", "u1", [spec], 5).status is ValidationStatus.ACCEPTED
    old = make_spec(target={"type": "endpoint", "url": "http://old:1"})
    r = RequestValidator().validate("r2", "u1", [old], 5)
    assert r.status is ValidationStatus.REJECTED and "allowlist" in r.issues[0].message


@pytest.mark.parametrize("url", ["http://quickpizza:3333/api", "ftp://quickpizza:3333", "http://quickpizza:3333?x=1",
                                 "http://user:pw@quickpizza:3333"])
def test_endpoint_must_be_an_origin(url):
    r = RequestValidator().validate("r1", "u1", [make_spec(target={"type": "endpoint", "url": url})], 5)
    # A different scheme or credentials also change the origin, so it is off the allowlist too (REJECTED).
    assert r.status is not ValidationStatus.ACCEPTED and IssueCode.SCHEMA_INVALID in codes(r)


# ----- uploaded image tar or Dockerfile zip (files made in a temporary folder) -----

def image_tar(tmp_path, names=("manifest.json", "abc/layer.tar")):
    path = tmp_path / "image.tar"
    with tarfile.open(path, "w") as tar:
        for name in names:
            info = tarfile.TarInfo(name)
            info.size = 2
            tar.addfile(info, io.BytesIO(b"[]"))
    return path


def service_zip(tmp_path, files):
    path = tmp_path / "service.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def upload_result(kind, path, limits=None):
    target = {"type": "docker_image", "port": 8080, "upload": {"kind": kind, "path": str(path)}}
    return RequestValidator(limits=limits).validate("r1", "u1", [make_spec(target=target)], 5)


def upload_issues(result):
    return [(i.field, i.code) for i in result.issues]


@pytest.mark.parametrize("names", [("manifest.json", "abc/layer.tar"), ("index.json", "blobs/sha256/x")],
                         ids=["docker-save", "oci-layout"])
def test_manifest_only_dummy_tar_is_rejected(tmp_path, names):
    assert upload_result("image_tar", image_tar(tmp_path, names)).status is ValidationStatus.BLOCKED


def test_complete_uploaded_image_is_accepted_without_image_name(image_archive):
    assert upload_result("image_tar", image_archive()).status is ValidationStatus.ACCEPTED


@pytest.mark.parametrize("files", [
    {"Dockerfile": "FROM python:3.12", "app.py": "print(1)"},
    {"shop/Dockerfile": "FROM python:3.12", "shop/app.py": "", "__MACOSX/shop/._Dockerfile": ""},
], ids=["at-top", "inside-one-folder"])
def test_dockerfile_zip_is_accepted(tmp_path, files):
    assert upload_result("dockerfile_zip", service_zip(tmp_path, files)).status is ValidationStatus.ACCEPTED


def test_docker_image_needs_an_upload_or_an_image_name():
    r = RequestValidator().validate("r1", "u1", [make_spec(target={"type": "docker_image", "port": 8080})], 5)
    assert upload_issues(r) == [("target.upload", IssueCode.MISSING_FIELD)]


def invalid_upload_cases(tmp_path):
    (tmp_path / "empty.tar").write_bytes(b"")
    (tmp_path / "random.bin").write_bytes(b"not an archive at all" * 10)
    return {
        "missing file": ("image_tar", tmp_path / "nowhere.tar"),
        "empty file": ("image_tar", tmp_path / "empty.tar"),
        "not a tar": ("image_tar", tmp_path / "random.bin"),
        "tar without manifest": ("image_tar", image_tar(tmp_path, names=("layer.tar",))),
        "zip sent as tar": ("image_tar", service_zip(tmp_path, {"Dockerfile": "FROM x"})),
        "not a zip": ("dockerfile_zip", tmp_path / "random.bin"),
        "zip without Dockerfile": ("dockerfile_zip", service_zip(tmp_path, {"app.py": ""})),
        "Dockerfile too deep": ("dockerfile_zip", service_zip(tmp_path, {"a/Dockerfile": "", "b/app.py": ""})),
        "parent path": ("dockerfile_zip", service_zip(tmp_path, {"Dockerfile": "", "../evil.sh": ""})),
        "absolute path": ("dockerfile_zip", service_zip(tmp_path, {"Dockerfile": "", "/etc/cron.d/x": ""})),
    }


@pytest.mark.parametrize("case", ["missing file", "empty file", "not a tar", "tar without manifest",
                                  "zip sent as tar", "not a zip", "zip without Dockerfile",
                                  "Dockerfile too deep", "parent path", "absolute path"])
def test_bad_upload_is_blocked(tmp_path, case):
    kind, path = invalid_upload_cases(tmp_path)[case]
    r = upload_result(kind, path)
    assert r.status is ValidationStatus.BLOCKED
    assert upload_issues(r) == [("target.upload", IssueCode.UPLOAD_INVALID)]


def test_upload_above_the_size_limit_is_blocked(tmp_path):
    r = upload_result("image_tar", image_tar(tmp_path), limits=PlatformLimits(max_upload_bytes=100))
    assert upload_issues(r) == [("target.upload", IssueCode.UPLOAD_INVALID)]
    assert "above the limit" in r.issues[0].message


def test_zip_that_unpacks_above_the_limit_is_blocked(tmp_path):
    # 5,000 zero bytes compress to a few dozen: the file is small, its contents are not.
    path = service_zip(tmp_path, {"Dockerfile": "FROM x", "big.bin": b"\0" * 5000})
    r = upload_result("dockerfile_zip", path, limits=PlatformLimits(max_upload_bytes=1000))
    assert path.stat().st_size < 1000
    assert upload_issues(r) == [("target.upload", IssueCode.UPLOAD_INVALID)]
    assert "unpacks to" in r.issues[0].message


def test_gzip_compressed_tar_is_blocked(tmp_path):
    # `docker save` does not compress; a .tar.gz is refused rather than decompressed without a limit.
    path = tmp_path / "image.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        info = tarfile.TarInfo("manifest.json")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"[]"))
    r = upload_result("image_tar", path)
    assert upload_issues(r) == [("target.upload", IssueCode.UPLOAD_INVALID)]


def test_zip_with_a_symlink_is_blocked(tmp_path):
    path = tmp_path / "service.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Dockerfile", "FROM x")
        link = zipfile.ZipInfo("link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(link, "/etc")
    r = upload_result("dockerfile_zip", path)
    assert upload_issues(r) == [("target.upload", IssueCode.UPLOAD_INVALID)]
    assert "unsafe path: link" in r.issues[0].message


def test_upload_outside_the_upload_root_is_rejected_before_it_is_opened(tmp_path, image_archive):
    root = tmp_path / "uploads"
    root.mkdir()
    limits = PlatformLimits(upload_root=str(root))
    # A path outside the root that does not even exist: rejected, not "not found", so it was never opened.
    r = upload_result("image_tar", tmp_path / "elsewhere" / "image.tar", limits=limits)
    assert r.status is ValidationStatus.REJECTED
    assert upload_issues(r) == [("target.upload", IssueCode.NOT_AUTHORIZED)]

    inside = root / "image.tar"
    inside.write_bytes(image_archive().read_bytes())
    assert upload_result("image_tar", inside, limits=limits).status is ValidationStatus.ACCEPTED


def test_symlink_out_of_the_upload_root_is_rejected(tmp_path):
    root = tmp_path / "uploads"
    root.mkdir()
    (root / "image.tar").symlink_to(image_tar(tmp_path))  # points outside the root
    r = upload_result("image_tar", root / "image.tar", limits=PlatformLimits(upload_root=str(root)))
    assert upload_issues(r) == [("target.upload", IssueCode.NOT_AUTHORIZED)]


def test_upload_root_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("ATLAS_UPLOAD_ROOT", "/data/uploads")
    assert PlatformLimits().upload_root == "/data/uploads"
    monkeypatch.delenv("ATLAS_UPLOAD_ROOT")
    assert PlatformLimits().upload_root is None  # not set: not checked
