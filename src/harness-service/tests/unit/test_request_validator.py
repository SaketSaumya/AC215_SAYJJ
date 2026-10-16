import socket
import threading
import time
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
    other = make_spec(max_cost_usd=2.5, max_experiments=5, target={"type": "docker_image", "image": "remi/other:1.0", "port": 8080})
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
