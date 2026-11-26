"""User flows (objective flow_verification): contract rules, Request Validator, policy, k6 script and evidence."""

import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.execution import ExecutionInput
from atlas_contracts.experiment import LoadProfile
from atlas_contracts.flow import MASK, flow_problems, mask_secrets
from atlas_contracts.request import IssueCode, ValidationStatus
from atlas_harness.executor.k6.flow_script import SECRETS_ENV, flow_environment
from atlas_harness.executor.k6.renderer import render_script
from atlas_harness.policy_validator.basic import check_experiment_rules
from atlas_harness.request_validator.validator import RequestValidator
from atlas_harness.result_processor.k6 import process

QUICKPIZZA_FLOW = {
    "name": "Rate a recommended pizza",
    "inputs": [{"name": "username", "value": "default"}, {"name": "password", "value": "12345678", "secret": True}],
    "steps": [
        {"name": "Log in", "method": "POST", "path": "/api/users/token/login",
         "body": {"username": "{{username}}", "password": "{{password}}"},
         "expect": {"status": 200, "checks": [{"path": "$.token", "op": "not_empty"}]},
         "extract": {"token": "$.token"}},
        {"name": "Get a recommendation", "method": "POST", "path": "/api/pizza",
         "headers": {"Authorization": "token {{token}}"}, "body": {"maxCaloriesPerSlice": 1000},
         "extract": {"pizza_id": "$.pizza.id"}},
        {"name": "Rate it", "method": "POST", "path": "/api/ratings",
         "headers": {"Authorization": "token {{token}}"}, "body": {"pizza_id": "{{pizza_id}}", "stars": 5},
         "expect": {"status": 201}},
        {"name": "See my ratings", "method": "GET", "path": "/api/ratings",
         "headers": {"Authorization": "token {{token}}"},
         "expect": {"checks": [{"path": "$.ratings", "op": "not_empty"}], "max_latency_ms": 2000}},
    ],
    "run": {"users": 2, "journeys_per_user": 5, "pass_threshold": 0.9, "max_duration_sec": 60},
}


def flow_spec(flow=None, **changes):
    spec = {
        "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
        "objective": {"type": "flow_verification"},
        "workload": {"method": "POST", "path": "/api/users/token/login"},
        "constraints": {
            "budget": {"max_experiments": 3, "max_total_runtime_sec": 600, "max_cost_usd": 5},
            "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 300},
        },
        "flow": deepcopy(QUICKPIZZA_FLOW if flow is None else flow),
    }
    spec.update(changes)
    return spec


def flow_load(users=2, journeys=5, seconds=60):
    return {"executor": "per-vu-iterations", "rate_rps": users, "duration_seconds": seconds, "warmup_seconds": 0,
            "pre_allocated_vus": users, "max_vus": users, "iterations": journeys}


def execution(spec=None):
    return ExecutionInput.model_validate({
        "campaign_id": "c", "experiment_id": "e", "run_id": "r",
        "campaign_spec": spec or flow_spec(),
        "experiment_spec": {"load": flow_load(), "hypothesis": "the journey completes"},
        "deployment": {"campaign_id": "c", "deployment_id": "d", "status": "READY", "project_name": "atlas-x",
                       "service_name": "target-x", "container_ids": ["c1"], "service_endpoint": "http://target-x:3333",
                       "host_endpoint": "http://127.0.0.1:49152"},
    })


# ---------- contract ----------

def test_variables_must_be_defined_before_use():
    flow = deepcopy(QUICKPIZZA_FLOW)
    flow["steps"][1]["extract"] = {}  # pizza_id is never saved, but step 3 uses it
    problems = flow_problems(CampaignSpec.model_validate(flow_spec(flow)).flow)
    assert problems == [
        ("flow.steps[2]", "step 3 (Rate it) uses {{pizza_id}} before any input or earlier step defines it"),
    ]
    assert flow_problems(CampaignSpec.model_validate(flow_spec()).flow) == []


@pytest.mark.parametrize("change", [{"path": "$token"}, {"path": "$.a b"}, {"op": "matches"}])
def test_bad_checks_are_rejected_by_the_schema(change):
    flow = deepcopy(QUICKPIZZA_FLOW)
    flow["steps"][0]["expect"]["checks"][0].update(change)
    with pytest.raises(ValidationError):
        CampaignSpec.model_validate(flow_spec(flow))


def test_secret_inputs_are_masked_wherever_a_spec_appears():
    spec = flow_spec()
    masked = mask_secrets({"specs": [spec], "messages": [{"data": {"spec": {"specs": [spec]}}}]})
    for item in (masked["specs"][0], masked["messages"][0]["data"]["spec"]["specs"][0]):
        assert item["flow"]["inputs"] == [{"name": "username", "value": "default"},
                                          {"name": "password", "value": MASK, "secret": True}]
    assert spec["flow"]["inputs"][1]["value"] == "12345678"  # the original is untouched


def test_journey_load_profile_needs_iterations_and_fixed_users():
    LoadProfile.model_validate(flow_load())
    with pytest.raises(ValidationError):
        LoadProfile.model_validate({**flow_load(), "iterations": None})
    with pytest.raises(ValidationError):
        LoadProfile.model_validate({**flow_load(), "pre_allocated_vus": 1})
    with pytest.raises(ValidationError):  # iterations belong to flows only
        LoadProfile.model_validate({"rate_rps": 10, "duration_seconds": 10, "pre_allocated_vus": 1, "max_vus": 1,
                                    "iterations": 3})


# ---------- Request Validator ----------

def validate(spec):
    return RequestValidator().validate("r1", "u1", [spec], 5)


def test_valid_flow_is_accepted():
    result = validate(flow_spec())
    assert result.status is ValidationStatus.ACCEPTED, result.issues
    assert result.specs[0].flow.run.users == 2


def test_flow_problems_and_limits_block_the_request():
    flow = deepcopy(QUICKPIZZA_FLOW)
    flow["steps"][2]["body"]["pizza_id"] = "{{pizza}}"
    flow["run"].update(users=500, max_duration_sec=600)
    result = validate(flow_spec(flow))
    fields = {issue.field for issue in result.issues}
    assert result.status is ValidationStatus.BLOCKED
    assert {"specs[0].flow.steps[2]", "specs[0].flow.run.users", "specs[0].flow.run.max_duration_sec"} <= fields


def test_flow_objective_and_flow_go_together():
    missing = validate(flow_spec(flow=None) | {"flow": None})
    assert IssueCode.MISSING_FIELD in {i.code for i in missing.issues}
    stray = validate(flow_spec(objective={"type": "capacity_estimation"}, slo={"p95_latency_ms": 300}))
    assert [i.field for i in stray.issues] == ["specs[0].flow"]


def test_flow_budget_counts_one_run_not_every_experiment():
    spec = flow_spec()
    spec["constraints"]["budget"]["max_experiments"] = 50  # would be 50 x 300 s for a capacity search
    spec["constraints"]["budget"]["max_cost_usd"] = 0.1
    assert validate(spec).status is ValidationStatus.ACCEPTED


# ---------- policy ----------

def policy_violations(load, spec=None):
    from atlas_contracts.experiment import ExperimentSpec
    from atlas_contracts.planning import RemainingBudget
    return check_experiment_rules(ExperimentSpec.model_validate({"load": load, "hypothesis": "h"}),
                                  CampaignSpec.model_validate(spec or flow_spec()),
                                  RemainingBudget(experiments=3, runtime_seconds=600, cost_usd=5))


def test_policy_authorizes_exactly_the_users_run_size():
    assert policy_violations(flow_load()) == []
    assert any("run size" in v for v in policy_violations(flow_load(users=3)))
    capacity = flow_spec(objective={"type": "capacity_estimation"}, slo={"p95_latency_ms": 300}, flow=None)
    assert any("flow_verification" in v for v in policy_violations(flow_load(), capacity))


# ---------- k6 script ----------

def read_constant(script, prefix):
    line = next(line for line in script.splitlines() if line.startswith(prefix))
    return json.loads(line[len(prefix):-1])


def test_flow_script_runs_the_users_journeys_and_keeps_secrets_out():
    request = execution()
    script = render_script(request)
    options = read_constant(script, "export const options = ")
    assert options["scenarios"]["flow"] == {"executor": "per-vu-iterations", "vus": 2, "iterations": 5,
                                            "maxDuration": "60s", "gracefulStop": "10s"}
    assert options["discardResponseBodies"] is False and options["maxRedirects"] == 0
    config = read_constant(script, "const flow = ")
    assert config["base"] == "http://target-x:3333" and len(config["steps"]) == 4
    assert config["inputs"] == {"username": "default"}
    assert "12345678" not in script  # the secret is passed in the environment instead
    assert flow_environment(request) == {SECRETS_ENV: json.dumps({"password": "12345678"})}
    for metric in ("flow_journeys", "flow_journeys_completed", "flow_step_ok", "flow_step_fail", "flow_step_duration"):
        assert f"'{metric}'" in script


def test_flow_script_refuses_an_invalid_flow():
    flow = deepcopy(QUICKPIZZA_FLOW)
    flow["steps"][0]["path"] = "//evil.example/login"
    with pytest.raises(ValueError, match="invalid flow"):
        render_script(execution(flow_spec(flow)))


# ---------- evidence ----------

def point(metric, value=1, **tags):
    return json.dumps({"type": "Point", "metric": metric, "data": {"time": "t", "value": value, "tags": tags}})


def evidence_for(tmp_path, lines, spec=None):
    raw = tmp_path / "metrics.json"
    raw.write_text("\n".join(lines) + "\n")
    request = {
        "experiment_id": "e", "run_id": "r", "campaign_spec": spec or flow_spec(),
        "experiment_spec": {"load": flow_load()},
        "execution_result": {"status": "SUCCEEDED", "result": {"artifacts": {"raw_metrics": str(raw)}}},
    }
    return process(request, tmp_path)


def test_evidence_names_the_breaking_step(tmp_path):
    lines = [point("flow_journeys") for _ in range(10)] + [point("flow_journeys_completed") for _ in range(8)]
    for step in range(4):
        lines += [point("flow_step_ok", step=str(step)) for _ in range(10 if step < 3 else 8)]
        lines += [point("flow_step_duration", 20 + step, step=str(step)) for _ in range(10)]
    lines += [point("flow_step_fail", step="3", reason="HTTP 401", sample='{"error":"authentication failed"}'),
              point("flow_step_fail", step="3", reason="HTTP 401")]
    evidence = evidence_for(tmp_path, lines)
    flow = evidence["flow"]
    assert evidence["quality"]["status"] == "VALID"
    assert (flow["journeys"], flow["completed"], flow["completion_rate"]) == (10, 8, 0.8)
    assert flow["verdict"] == "FAIL"  # 80% is below the 90% threshold
    assert flow["steps"][3]["failures"] == [
        {"reason": "HTTP 401", "count": 2, "sample": '{"error":"authentication failed"}'},
    ]
    assert flow["steps"][0]["name"] == "Log in" and flow["steps"][0]["p95_ms"] == 20.0
    assert "breaks at step 4 (See my ratings): HTTP 401 in 2 journey(s)" in flow["summary"]
    assert evidence_for(tmp_path, []) == evidence  # cached: processing again gives the same answer


def test_all_journeys_completing_passes_and_none_running_is_invalid(tmp_path):
    ok = [point("flow_journeys"), point("flow_journeys_completed")] * 10
    (tmp_path / "a").mkdir()
    flow = evidence_for(tmp_path / "a", ok)["flow"]
    assert flow["verdict"] == "PASS" and flow["summary"] == "All 10 journeys completed."
    (tmp_path / "b").mkdir()
    empty = evidence_for(tmp_path / "b", [point("http_reqs")])
    assert empty["quality"]["status"] == "INVALID" and empty["flow"]["verdict"] == "FAIL"


# ---------- built-in variables and URL privacy ----------

def test_built_in_variables_are_known_and_unknown_ones_are_reported():
    flow = deepcopy(QUICKPIZZA_FLOW)
    flow["steps"][2]["body"] = {"id": "{{$id}}", "ref": "order-{{$uuid}}-{{$user}}-{{$journey}}"}
    assert flow_problems(CampaignSpec.model_validate(flow_spec(flow)).flow) == []
    flow["steps"][2]["body"] = {"id": "{{$random}}"}
    [(field, message)] = flow_problems(CampaignSpec.model_validate(flow_spec(flow)).flow)
    assert field == "flow.steps[2]" and "not a built-in variable" in message
    with pytest.raises(ValidationError):  # "$" is reserved for built-ins
        CampaignSpec.model_validate(flow_spec({**flow, "inputs": [{"name": "$id", "value": "1"}]}))


def test_flow_script_never_records_urls_and_gives_each_run_its_own_id_range():
    request = execution()
    script = render_script(request)
    options = read_constant(script, "export const options = ")
    assert "url" not in options["systemTags"] and "error" not in options["systemTags"]
    assert "name" in options["systemTags"]
    assert "name: step.path" in script  # requests are named by the path template, not the filled-in URL
    config = read_constant(script, "const flow = ")
    other = read_constant(render_script(execution().model_copy(update={"run_id": "another-run"})), "const flow = ")
    assert config["journeys_per_user"] == 5 and 1_000_000_000 <= config["id_base"] < 10_000_000_000
    assert config["id_base"] != other["id_base"] and config["id_base"] % 1_000_000 == 0


def test_check_values_can_use_variables_defined_earlier():
    flow = deepcopy(QUICKPIZZA_FLOW)
    flow["steps"][1]["expect"] = {"checks": [{"path": "$.pizza.id", "op": "equals", "value": "{{order_id}}"}]}
    problems = flow_problems(CampaignSpec.model_validate(flow_spec(flow)).flow)
    assert problems == [("flow.steps[1]", "step 2 (Get a recommendation) uses {{order_id}} before any input or earlier"
                         " step defines it")]
    flow["steps"][1]["expect"]["checks"][0]["value"] = "{{token}}"
    assert flow_problems(CampaignSpec.model_validate(flow_spec(flow)).flow) == []


def test_check_values_are_filled_in_like_bodies(tmp_path):
    """Runs the script's check helpers under Node (skipped without it): "{{pet_id}}" keeps its type, a template
    inside text is filled in, and the failure reason shows the template, not the value."""
    import shutil
    import subprocess

    from atlas_harness.executor.k6 import flow_script

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    js = flow_script._FLOW_JS
    helpers = js[js.index("const VAR"):js.index("const SENSITIVE")]
    helpers += js[js.index("function text"):js.index("function sample")]
    probe = helpers + """
const vars = {pet_id: 7, name: 'Rex', secret_pw: 'hunter2'};
const body = '{"id": 7, "name": "pet Rex", "tags": [7]}';
const step = (checks) => ({expect: {status: null, checks, max_latency_ms: null}, extract: {}});
const res = {status: 200, body, timings: {duration: 1}};
console.log(JSON.stringify([
  failure(step([{path: '$.id', op: 'equals', value: '{{pet_id}}'}]), res, vars),
  failure(step([{path: '$.name', op: 'equals', value: 'pet {{name}}'}]), res, vars),
  failure(step([{path: '$.tags', op: 'contains', value: '{{pet_id}}'}]), res, vars),
  failure(step([{path: '$.name', op: 'equals', value: '{{secret_pw}}'}]), res, vars),
]));
"""
    script = tmp_path / "probe.js"
    script.write_text(probe)
    out = json.loads(subprocess.run([node, str(script)], capture_output=True, text=True, check=True).stdout)
    assert out[:3] == [None, None, None]
    assert out[3] == "check failed: $.name equals {{secret_pw}}"


def test_response_samples_are_redacted_before_they_are_stored(tmp_path):
    """Runs the script's sample() under Node (skipped without it). Credentials are removed whether or not a step
    saved them: sensitive JSON fields, token-shaped values, and secret values in escaped and encoded forms."""
    import shutil
    import subprocess

    from atlas_harness.executor.k6 import flow_script

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    js = flow_script._FLOW_JS
    helpers = js[js.index("const VAR"):js.index("let samples")]
    helpers += js[js.index("function text"):js.index("function uuid")]
    probe = "const secrets = {password: 'a\"b-pass'};\n" + helpers + r"""
const pw = {password: 'a"b-pass'};
console.log(JSON.stringify([
  sample(JSON.stringify({error: 'bad login', echo: 'a"b-pass'}), pw),
  sample('{"token":"response-token-secret","id":3}', {}),
  sample('{"data":{"access":"eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl"}}', {}),
  sample('session_id=abc123def; theme=dark', {}),
  sample('<p>you sent a%22b-pass</p>', pw),
  sample('{"error":"authentication failed"}', {}),
  sample('anything', {password: 'ab'}),
  sample('x'.repeat(250) + 'a"b-pass', pw),
]));
"""
    script = tmp_path / "probe.js"
    script.write_text(probe)
    out = json.loads(subprocess.run([node, str(script)], capture_output=True, text=True, check=True).stdout)
    assert out[0] == '{"error":"bad login","echo":"••••"}'
    assert out[1] == '{"token":"••••","id":3}'
    assert out[2] == '{"data":{"access":"••••"}}'
    assert out[3] == "session_id=••••; theme=dark"
    assert out[4] == "<p>you sent ••••</p>"
    assert out[5] == '{"error":"authentication failed"}'  # nothing sensitive: kept as it was
    assert out[6].startswith("(no sample")  # a secret too short to mask safely
    assert len(out[7]) == 200 and "b-pass" not in out[7]
    assert not any("response-token-secret" in s or 'b-pass' in s for s in out)
