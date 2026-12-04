import json

import pytest

from atlas_contracts.execution import ExecutionInput
from atlas_harness.executor.k6.renderer import render_script


def read_constant(script, prefix):
    """Read a JSON constant embedded in the generated script."""
    line = next(
        line for line in script.splitlines()
        if line.startswith(prefix)
    )
    return json.loads(line[len(prefix):-1])


def test_load_parameters_are_preserved(execution_input):
    script = render_script(execution_input)
    options = read_constant(script, "export const options = ")
    scenario = options["scenarios"]["experiment"]

    assert scenario == {
        "executor": "constant-arrival-rate",
        "rate": 100,
        "timeUnit": "1s",
        "duration": "70s",
        "preAllocatedVUs": 10,
        "maxVUs": 20,
        "gracefulStop": "0s",
    }

    assert options["maxRedirects"] == 0


def test_uses_service_endpoint_and_approved_request(execution_input):
    script = render_script(execution_input)
    config = read_constant(script, "const config = ")

    assert config["url"] == "http://target-test:80/"
    assert config["method"] == "GET"
    assert config["headers"] == {}
    assert config["body"] is None
    assert config["warmup_ms"] == 10000


def test_json_body_and_special_characters_survive(execution_input):
    data = execution_input.model_dump()
    body = {
        "message": '中文、引号 "、反斜杠 \\ 和换行\n',
    }
    headers = {
        "Content-Type": "application/json",
        "X-Test": 'a"b\\c',
    }
    data["campaign_spec"]["workload"].update({
        "method": "POST",
        "path": "/items?mode=test",
        "headers": headers,
        "body": body,
    })
    request = ExecutionInput.model_validate(data)

    script = render_script(request)
    config = read_constant(script, "const config = ")

    assert config["method"] == "POST"
    assert config["url"] == "http://target-test:80/items?mode=test"
    assert config["headers"] == headers
    assert json.loads(config["body"]) == body


@pytest.mark.parametrize("path", [
    "https://example.com/",
    "//example.com/",
    "/bad path",
    "/bad\\path",
    "/items#fragment",
])
def test_invalid_request_path_is_rejected(execution_input, path):
    data = execution_input.model_dump()
    data["campaign_spec"]["workload"]["path"] = path
    request = ExecutionInput.model_validate(data)

    with pytest.raises(ValueError, match="relative request path"):
        render_script(request)


def test_structured_body_requires_json_content_type(execution_input):
    data = execution_input.model_dump()
    data["campaign_spec"]["workload"].update({
        "method": "POST",
        "body": {"item": 1},
        "headers": {},
    })
    request = ExecutionInput.model_validate(data)

    with pytest.raises(ValueError, match="Content-Type"):
        render_script(request)


def test_zero_warmup_changes_total_duration(execution_input):
    data = execution_input.model_dump()
    data["experiment_spec"]["load"]["warmup_seconds"] = 0
    request = ExecutionInput.model_validate(data)

    script = render_script(request)
    options = read_constant(script, "export const options = ")
    config = read_constant(script, "const config = ")

    assert options["scenarios"]["experiment"]["duration"] == "60s"
    assert config["warmup_ms"] == 0
