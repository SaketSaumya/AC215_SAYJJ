from atlas_contracts.request import IssueCode, ValidationStatus
from atlas_harness.request_validator.validator import PlatformLimits, RequestValidator


def make_spec(**overrides):
    spec = {
        "target": {"type": "docker_image", "image": "remi/shop:1.0", "port": 8080},
        "objective": {"type": "capacity_estimation"},
        "slo": {"p99_latency_ms": 200},
        "workload": {"method": "POST", "path": "/order", "body": {"item_id": 1}},
        "constraints": {
            "budget": {"max_experiments": 10, "max_total_runtime_sec": 3600, "max_cost_usd": 5},
            "execution": {"max_rps": 5000, "max_concurrency": 500, "max_experiment_duration_sec": 300},
        },
    }
    spec.update(overrides)
    return spec


def codes(result):
    return {i.code for i in result.issues}


def test_valid_image_spec_is_accepted():
    r = RequestValidator().validate("r1", "u1", make_spec())
    assert r.status is ValidationStatus.ACCEPTED
    assert r.spec is not None and r.issues == []


def test_bad_schema_is_blocked():
    r = RequestValidator().validate("r1", "u1", make_spec(objective={"type": "make_it_fast"}))
    assert r.status is ValidationStatus.BLOCKED
    assert codes(r) == {IssueCode.SCHEMA_INVALID}


def test_capacity_without_slo_is_blocked():
    r = RequestValidator().validate("r1", "u1", make_spec(slo={}))
    assert r.status is ValidationStatus.BLOCKED
    assert IssueCode.SLO_REQUIRED in codes(r)


def test_git_repo_is_rejected():
    r = RequestValidator().validate("r1", "u1", make_spec(target={"type": "git_repo"}))
    assert r.status is ValidationStatus.REJECTED
    assert IssueCode.TARGET_UNSUPPORTED in codes(r)


def test_image_owned_by_someone_else_is_rejected():
    class NobodyOwnsIt:
        def owns(self, user_id, image):
            return False

    r = RequestValidator(ownership=NobodyOwnsIt()).validate("r1", "u1", make_spec())
    assert r.status is ValidationStatus.REJECTED
    assert IssueCode.NOT_AUTHORIZED in codes(r)


def test_endpoint_must_be_sample_service():
    ok = make_spec(target={"type": "endpoint", "url": "http://quickpizza:3333"})
    bad = make_spec(target={"type": "endpoint", "url": "https://someone-else.com"})
    v = RequestValidator()
    assert v.validate("r1", "u1", ok).status is ValidationStatus.ACCEPTED
    assert v.validate("r2", "u1", bad).status is ValidationStatus.REJECTED


def test_all_failures_are_reported():
    spec = make_spec(slo={})
    spec["constraints"]["execution"]["max_rps"] = 999_999
    spec["constraints"]["execution"]["max_experiment_duration_sec"] = 7200
    r = RequestValidator(limits=PlatformLimits(max_experiment_duration_sec=10_000)).validate("r1", "u1", spec)
    assert {IssueCode.SLO_REQUIRED, IssueCode.LIMIT_EXCEEDS_PLATFORM,
            IssueCode.CONFLICTING_CONSTRAINTS} <= codes(r)


def test_unreachable_target_is_blocked_and_probe_skipped_when_unauthorized():
    calls = []

    def failing_probe(spec):
        calls.append(spec)
        return "image not found in registry"

    r = RequestValidator(probe=failing_probe).validate("r1", "u1", make_spec())
    assert r.status is ValidationStatus.BLOCKED
    assert IssueCode.IMAGE_NOT_FOUND in codes(r)

    class NobodyOwnsIt:
        def owns(self, user_id, image):
            return False

    calls.clear()
    RequestValidator(ownership=NobodyOwnsIt(), probe=failing_probe).validate("r2", "u1", make_spec())
    assert calls == []  # never touch the network for an unauthorized target