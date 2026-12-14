"""The system-test gate must reject stubs, unusable evidence, fallback and timeouts."""

from copy import deepcopy
import importlib
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest


@pytest.fixture
def live(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    return importlib.import_module("smoke_live")


@pytest.fixture
def scenario(live, monkeypatch):
    state = {"approved": False, "stopped": False}
    mode = "gemini"
    experiment = {
        "status": "FINISHED",
        "runs": [{"status": "SUCCEEDED", "result": {"artifacts": {"raw_metrics": "/metrics.json"}}}],
        "evidence": {"quality": {"status": "VALID"}, "requests": 200, "achieved_rps": 10},
        "analysis": {"status": "SUCCEEDED", "mode": mode, "usage": [{"input_tokens": 12}]},
    }
    responses = {
        "coordinator": {"status": "ready", "stubbed_services": []},
        "agents": {"analysis_history": "mongodb", "agents": dict.fromkeys(
            ("request_understanding", "planning", "provisioning", "analysis"), mode)},
        "/experiments": [experiment], "/history": [{"offered_rps": 10}],
        "/report": {"headline": "Characterized"}, "/deployments": [{"cleaned": True}],
    }
    spec = deepcopy(live.SPEC["specs"][0])
    spec["target"] = live.QUICKPIZZA

    def call(client, method, path, body=None):
        if path == "/":
            return 200, '<div id="root"></div>'
        if path == "/readyz":
            return 200, responses["agents" if client.base == "agents" else "coordinator"]
        if method == "POST" and path == "/api/v1/campaigns":
            state["created"] = True
            return 202, {"id": "ci-test"}
        if method == "POST" and path.endswith("/approve"):
            state["approved"] = True
            return 200, {}
        if method == "POST" and path.endswith("/stop"):
            state["stopped"] = True
            return 202, {}
        suffix = path.removeprefix("/api/v1/campaigns/ci-test")
        if suffix:
            return 200, responses[suffix]
        return 200, {
            "status": "FINISHED" if state["approved"] or state["stopped"] else "ACTIVE",
            "phase": "AWAITING_APPROVAL", "spec_version": 1, "specs": [spec],
        }

    monkeypatch.setattr(live.Smoke, "call", call)
    return live.LiveSmoke("coordinator", "agents", mode), responses, state, spec


def test_real_campaign_contract_and_junit(live, scenario, tmp_path):
    smoke, _, state, _ = scenario
    report = tmp_path / "system.xml"
    assert live.execute(smoke, report) == 0
    assert state["approved"]
    assert ET.parse(report).getroot().get("failures") == "0"


@pytest.mark.parametrize("component", ["coordinator", "request_understanding", "planning", "provisioning", "analysis"])
def test_no_stub_or_rules_fallback_in_ai_test(live, scenario, tmp_path, component):
    smoke, responses, state, _ = scenario
    if component == "coordinator":
        responses["coordinator"]["stubbed_services"] = ["harness"]
    else:
        responses["agents"]["agents"][component] = "rules"
    report = tmp_path / "system.xml"
    assert live.execute(smoke, report) == 1
    assert "created" not in state
    assert ET.parse(report).getroot().find("testcase/failure") is not None


@pytest.mark.parametrize("problem", ["metrics", "quality", "requests", "analysis", "usage", "cleanup"])
def test_completion_requires_real_evidence_and_analysis(live, scenario, tmp_path, problem):
    smoke, responses, _, _ = scenario
    experiment = responses["/experiments"][0]
    if problem == "metrics":
        experiment["runs"][0]["result"] = {}
    elif problem == "quality":
        experiment["evidence"]["quality"]["status"] = "PARTIAL"
    elif problem == "requests":
        experiment["evidence"]["requests"] = 0
    elif problem == "analysis":
        experiment["analysis"]["mode"] = "rules"
    elif problem == "usage":
        experiment["analysis"]["usage"] = []
    else:
        responses["/deployments"][0]["cleaned"] = False
    assert live.execute(smoke, tmp_path / "result.xml") == 1


def test_expanded_budget_is_not_approved_and_campaign_is_stopped(live, scenario, tmp_path):
    smoke, _, state, spec = scenario
    spec["constraints"]["budget"]["max_experiments"] = 2
    assert live.execute(smoke, tmp_path / "result.xml") == 1
    assert not state["approved"]
    assert state["stopped"]


def test_timeout_produces_failure_report_and_stops_campaign(live, scenario, tmp_path, monkeypatch):
    smoke, _, state, _ = scenario
    original = smoke.poll

    def timeout(approved=False):
        if not state["stopped"]:
            raise TimeoutError("test timeout")
        return original(approved)

    monkeypatch.setattr(smoke, "poll", timeout)
    report = tmp_path / "result.xml"
    assert live.execute(smoke, report) == 1
    assert state["stopped"]
    assert "timeout" in ET.parse(report).getroot().find("testcase/failure").get("message")


def test_custom_target_isolated_and_guarded(live, scenario, tmp_path):
    original, _, state, spec = scenario
    target = {"type": "docker_image", "git": {"url": "https://github.com/traefik/whoami", "ref": "v1.11.0"},
              "port": 80, "health_path": "/"}
    smoke = live.LiveSmoke(original.base, "agents", "gemini", target=target)
    spec["target"] = deepcopy(target)
    target["port"] = 9999
    assert smoke.target["port"] == 80
    assert live.SPEC["target"] == live.QUICKPIZZA
    assert live.execute(smoke, tmp_path / "custom.xml") == 0
    assert state["approved"]
    state["approved"] = False
    spec["target"]["port"] = 9999
    assert live.execute(smoke, tmp_path / "wrong-target.xml") == 1
    assert not state["approved"]
