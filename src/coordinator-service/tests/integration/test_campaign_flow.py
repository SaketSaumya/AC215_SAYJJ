"""Whole campaigns through the public API, with agents and harness stubbed (shared contracts for request and
provisioning, drafts for the rest)."""

API = "/api/v1/campaigns"


async def _create(client, **body):
    response = await client.post(API, json=body)
    assert response.status_code == 202, response.text
    return response.json()["id"]


async def _get(client, campaign_id):
    response = await client.get(f"{API}/{campaign_id}")
    assert response.status_code == 200, response.text
    return response.json()


async def _approve(client, runner, campaign_id):
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["phase"] == "AWAITING_APPROVAL", detail
    response = await client.post(f"{API}/{campaign_id}/approve", json={"spec_version": detail["spec_version"]})
    assert response.status_code == 200, response.text
    return response.json()


async def test_capacity_campaign_runs_to_a_final_report(client, runner, app):
    campaign_id = await _create(client, intent="Find the capacity of ghcr.io/grafana/quickpizza-local:latest")
    await runner.run_until_idle()

    detail = await _get(client, campaign_id)
    assert detail["phase"] == "AWAITING_APPROVAL"
    assert detail["validation"]["status"] == "ACCEPTED"
    assert detail["spec"]["target"] == {
        "type": "docker_image",
        "url": None,
        "image": "ghcr.io/grafana/quickpizza-local:latest",
        "upload": None,
        "git": None,
        "port": 3333,
        "health_path": "/",
        "env": {},
    }

    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()

    detail = await _get(client, campaign_id)
    assert detail["status"] == "FINISHED"
    assert detail["stop_reason"] == "OBJECTIVE_REACHED"
    capacity = detail["estimate"]["capacity"]
    assert capacity["lower_rps"] <= 320 < capacity["upper_rps"]  # stub service capacity is 320 rps
    assert capacity["relative_width"] <= 0.10
    assert detail["remaining_budget"]["cost_usd"] < 2.5  # cost charged per second of experiment time

    report = (await client.get(f"{API}/{campaign_id}/report")).json()
    assert report["status"] == "FINISHED" and report["findings"] and report["experiments"]

    events = (await client.get(f"{API}/{campaign_id}/events")).json()["items"]
    types = [e["type"] for e in events]
    assert types.count("round.joined") == len(report["experiments"])
    assert "manifests.approved" in types and "cleanup.done" in types and "campaign.finished" in types
    assert app.state.gateway.stubs.deployments == {}  # every deployment was cleaned up

    deployments = (await client.get(f"{API}/{campaign_id}/deployments")).json()
    assert deployments[0]["worker"]["status"] == "DELETED"
    assert deployments[0]["proposal"]["compose_yaml"].startswith("name: atlas-")


async def test_incomplete_request_asks_and_resumes_with_the_draft(client, runner):
    campaign_id = await _create(client, intent="How fast is my service?")
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["phase"] == "NEEDS_INPUT"
    assert detail["pending_questions"]
    draft = (await client.get(f"{API}/{campaign_id}/draft")).json()["draft"]
    assert draft["round"] == 1 and draft["missing_fields"] == ["target"]

    answer = {"content": "", "spec": {"target": {"type": "docker_image", "image": "repo/app:1.0", "port": 8080}}}
    response = await client.post(f"{API}/{campaign_id}/messages", json=answer)
    assert response.status_code == 202, response.text
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["phase"] == "AWAITING_APPROVAL"
    assert detail["spec"]["target"]["image"] == "repo/app:1.0"  # the user's value wins
    assert detail["spec"]["target"]["port"] == 8080


async def test_one_request_with_two_campaigns_creates_linked_campaigns(client, runner, app):
    spec = {
        "specs": [
            {},
            {
                "objective": {"type": "performance_characterization"},
                "workload": {"method": "GET", "path": "/", "target_rps": 150},
            },
        ]
    }
    campaign_id = await _create(client, intent="capacity of quickpizza, and characterize it at 150 rps", spec=spec)
    approved = await _approve(client, runner, campaign_id)
    assert len(approved["specs"]) == 2
    assert len(approved["related_campaign_ids"]) == 1
    sibling_id = approved["related_campaign_ids"][0]

    await runner.run_until_idle()
    primary, sibling = await _get(client, campaign_id), await _get(client, sibling_id)
    assert primary["status"] == sibling["status"] == "FINISHED"
    assert primary["objective"] == "capacity_estimation"
    assert sibling["objective"] == "performance_characterization"
    assert sibling["session_id"] == primary["session_id"] and sibling["campaign_index"] == 1
    assert sibling["experiments"] == 1  # one measurement at the requested 150 rps
    listed = (await client.get(API)).json()["items"]
    assert {c["id"] for c in listed} == {campaign_id, sibling_id}
    assert app.state.gateway.stubs.deployments == {}


async def test_allowlisted_endpoint_runs_without_a_deployment(client, runner, app):
    """A running endpoint is registered (allowlist + health) instead of deployed; k6 runs against it."""
    stubs = app.state.gateway.stubs
    campaign_id = await _create(client, intent="capacity of http://quickpizza:3333")
    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["status"] == "FINISHED", detail.get("last_error")
    assert detail["target"] == "http://quickpizza:3333"
    assert "register_endpoint" in stubs.calls and "provisioning" not in stubs.calls and "deploy" not in stubs.calls
    run = next(iter(stubs.runs.values()))["request"]
    assert run.deployment.backend == "external" and run.deployment.service_endpoint == "http://quickpizza:3333"
    assert stubs.deployments == {}  # every round's registration was forgotten at cleanup
    assert (await client.get("/api/v1/targets/endpoints")).json()["items"] == ["http://quickpizza:3333"]


async def test_endpoint_off_the_allowlist_fails_without_load(client, runner, app):
    stubs = app.state.gateway.stubs
    stubs.allowed = ()  # an administrator removed it after the request was validated
    campaign_id = await _create(client, intent="capacity of http://quickpizza:3333")
    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["status"] == "FAILED" and "submit_run" not in stubs.calls
    assert any("allowlist" in e["message"] for e in (await client.get(f"{API}/{campaign_id}/events")).json()["items"])


async def test_coordinator_sends_lareinas_planning_and_execution_requests(client, runner, app):
    stubs = app.state.gateway.stubs
    seen = {"planning": [], "submit_run": []}
    for name in seen:
        original = getattr(stubs, f"_{name}")

        def spy(body, params, original=original, name=name):
            seen[name].append(body)
            return original(body, params)

        setattr(stubs, f"_{name}", spy)

    campaign_id = await _create(client, intent="capacity of quickpizza")
    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()

    first = seen["planning"][0]
    assert set(first) == {"campaign_id", "campaign_spec", "iteration", "remaining_budget", "history"}
    assert first["history"] == []  # nothing measured before round 1
    # Every later round sees all earlier experiments, read back from the evidence store
    for n, request in enumerate(seen["planning"][1:], start=1):
        assert [h["iteration"] for h in request["history"]] == list(range(1, n + 1))
    last = seen["planning"][-1]["history"][-1]
    assert last["status"] == "FINISHED" and last["quality"] == "VALID" and last["slo_results"]
    assert last["findings"] and last["offered_rps"] == last["proposal"]["load"]["rate_rps"]
    assert first["iteration"] == 1 and first["remaining_budget"] == {
        "experiments": 8,
        "runtime_seconds": 1800,
        "cost_usd": 2.5,
    }
    assert all(isinstance(b["remaining_budget"]["runtime_seconds"], int) for b in seen["planning"])
    run = seen["submit_run"][0]
    assert run["deployment"]["status"] == "READY" and run["deployment"]["campaign_id"] == campaign_id
    assert set(run) == {"campaign_id", "experiment_id", "run_id", "campaign_spec", "experiment_spec", "deployment"}

    planning = (await client.get(f"{API}/{campaign_id}/planning")).json()
    assert planning[0]["type"] == "PROPOSE" and planning[0]["justification"]["rationale"]
    assert isinstance(planning[0]["proposal"]["load"]["rate_rps"], int)  # LoadProfile is strict about ints
    experiment = (await client.get(f"{API}/{campaign_id}/experiments")).json()[0]
    assert experiment["runs"][0]["status"] == "SUCCEEDED" and experiment["runs"][0]["result"]["exit_code"] == 0


async def test_blocked_request_goes_back_to_the_user(client, runner, app):
    stubs = app.state.gateway.stubs
    original = stubs._request_validation
    calls = []

    def block_first(body, params):
        calls.append(1)
        if len(calls) == 1:
            return {
                "request_id": body["request_id"],
                "status": "BLOCKED",
                "specs": [],
                "issues": [{"field": "specs[0].slo", "code": "SLO_REQUIRED", "message": "add an SLO"}],
            }
        return original(body, params)

    stubs._request_validation = block_first
    campaign_id = await _create(client, intent="capacity of quickpizza")
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["phase"] == "NEEDS_INPUT" and "specs[0].slo: add an SLO" in detail["pending_questions"]
    draft = (await client.get(f"{API}/{campaign_id}/draft")).json()["draft"]
    assert draft["session_id"] == detail["session_id"] and "target" in draft

    await client.post(f"{API}/{campaign_id}/messages", json={"content": "p95 under 300 ms"})
    await runner.run_until_idle()
    assert (await _get(client, campaign_id))["phase"] == "AWAITING_APPROVAL"


async def test_stop_during_a_round_cleans_up_and_reports(client, runner, app):
    campaign_id = await _create(client, intent="capacity of quickpizza")
    await _approve(client, runner, campaign_id)
    for _ in range(10):
        await runner.tick()
        if app.state.gateway.stubs.deployments:
            break
    assert app.state.gateway.stubs.deployments  # something is deployed

    response = await client.post(f"{API}/{campaign_id}/stop", json={"reason": "test stop"})
    assert response.status_code == 202
    await runner.run_until_idle()

    detail = await _get(client, campaign_id)
    assert detail["status"] == "CANCELLED" and detail["stop_reason"] == "CANCELLED"
    assert app.state.gateway.stubs.deployments == {}
    assert (await client.get(f"{API}/{campaign_id}/report")).status_code == 200


async def test_decline_cancels_without_deploying(client, runner, app):
    campaign_id = await _create(client, intent="capacity of quickpizza")
    await runner.run_until_idle()
    await client.post(f"{API}/{campaign_id}/decline", json={"reason": "not now"})
    await runner.run_until_idle()
    assert (await _get(client, campaign_id))["status"] == "CANCELLED"
    assert "deploy" not in app.state.gateway.stubs.calls


async def test_approving_an_old_spec_version_conflicts(client, runner):
    campaign_id = await _create(client, intent="capacity of quickpizza")
    await runner.run_until_idle()
    response = await client.post(f"{API}/{campaign_id}/approve", json={"spec_version": 99})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "STALE_SPEC_VERSION"


async def test_campaigns_are_private_to_their_owner(client, runner):
    campaign_id = await _create(client, intent="capacity of quickpizza")
    response = await client.get(f"{API}/{campaign_id}", headers={"X-Dev-User": "someone-else"})
    assert response.status_code == 403
    listed = (await client.get(API, headers={"X-Dev-User": "someone-else"})).json()["items"]
    assert listed == []


async def test_kill_switch_stops_everything_and_blocks_new_campaigns(client, runner):
    campaign_id = await _create(client, intent="capacity of quickpizza")
    admin = {"X-Dev-Role": "admin"}
    assert (await client.put("/api/v1/admin/kill-switch", json={"launches_enabled": False})).status_code == 403
    response = await client.put("/api/v1/admin/kill-switch", json={"launches_enabled": False}, headers=admin)
    assert response.json()["stopped_campaigns"] == 1
    await runner.run_until_idle()
    assert (await _get(client, campaign_id))["status"] == "CANCELLED"
    response = await client.post(API, json={"intent": "capacity of quickpizza"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "LAUNCHES_DISABLED"


async def test_owner_routers_serve_their_views(client, runner):
    campaign_id = await _create(client, intent="capacity of quickpizza")
    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()
    for path in (
        "planning",
        "experiments",
        "deployments",
        "evidence",
        "estimate",
        "feedback",
        "stop-decisions",
        "policy-decisions",
        "messages",
        "draft",
        "specs",
    ):
        response = await client.get(f"{API}/{campaign_id}/{path}")
        assert response.status_code == 200, (path, response.text)
    experiments = (await client.get(f"{API}/{campaign_id}/experiments")).json()
    run_id = experiments[0]["run_ids"][0]
    assert (await client.get(f"{API}/{campaign_id}/runs/{run_id}")).status_code == 200
    assert (await client.get("/api/v1/targets")).json()["items"][0]["target"]["type"] == "docker_image"


async def test_approving_a_campaign_adds_its_image_to_the_users_targets(client, runner):
    async def answered(image, port):
        campaign_id = await _create(client, intent="How fast is my service?")
        await runner.run_until_idle()
        answer = {"content": "", "spec": {"target": {"type": "docker_image", "image": image, "port": port}}}
        assert (await client.post(f"{API}/{campaign_id}/messages", json=answer)).status_code == 202
        return campaign_id

    campaign_id = await answered("repo/app", 8080)
    assert [t["id"] for t in (await client.get("/api/v1/targets")).json()["items"]] == ["quickpizza"]

    await _approve(client, runner, campaign_id)
    targets = (await client.get("/api/v1/targets")).json()["items"]
    assert [t["name"] for t in targets] == ["QuickPizza", "app"]
    assert targets[1]["approved"] is True
    assert targets[1]["target"] == {
        "type": "docker_image", "image": "repo/app:latest", "port": 8080, "health_path": None,
    }

    # Approving the same image again, or the shared QuickPizza image, adds nothing.
    await _approve(client, runner, await answered("repo/app:latest", 9090))
    await _approve(client, runner, await _create(client, intent="capacity of quickpizza"))
    targets = (await client.get("/api/v1/targets")).json()["items"]
    assert len(targets) == 2 and targets[1]["target"]["port"] == 9090  # the latest approval's settings

    # Another user sees only the shared target.
    others = (await client.get("/api/v1/targets", headers={"X-Dev-User": "someone-else"})).json()["items"]
    assert [t["id"] for t in others] == ["quickpizza"]


PIZZA_FLOW = {
    "name": "Rate a recommended pizza",
    "inputs": [{"name": "username", "value": "default"}, {"name": "password", "value": "s3cret-pass", "secret": True}],
    "steps": [
        {"name": "Log in", "method": "POST", "path": "/api/users/token/login",
         "body": {"username": "{{username}}", "password": "{{password}}"}, "extract": {"token": "$.token"}},
        {"name": "Get a recommendation", "method": "POST", "path": "/api/pizza",
         "headers": {"Authorization": "token {{token}}"}, "extract": {"pizza_id": "$.pizza.id"}},
        {"name": "Rate it", "method": "POST", "path": "/api/ratings",
         "body": {"pizza_id": "{{pizza_id}}", "stars": 5}, "expect": {"status": 201}},
        {"name": "See my ratings", "method": "GET", "path": "/api/ratings",
         "headers": {"Authorization": "token {{token}}"}},
    ],
    "run": {"users": 4, "journeys_per_user": 5, "pass_threshold": 1.0, "max_duration_sec": 120},
}
FLOW_REQUEST = {
    "target": {"type": "docker_image", "image": "ghcr.io/grafana/quickpizza-local:latest", "port": 3333},
    "specs": [{"objective": {"type": "flow_verification"},
               "workload": {"method": "POST", "path": "/api/users/token/login"}, "flow": PIZZA_FLOW}],
}


async def test_user_flow_runs_once_without_planning_and_reports_each_step(client, runner, app):
    stubs = app.state.gateway.stubs
    campaign_id = await _create(client, intent="", spec=FLOW_REQUEST)
    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    assert detail["status"] == "FINISHED" and detail["experiments"] == 1, detail.get("last_error")
    assert "planning" not in stubs.calls and "analysis" not in stubs.calls
    run = next(iter(stubs.runs.values()))["request"]
    load = run.experiment_spec.load
    assert (load.executor, load.max_vus, load.iterations, load.duration_seconds) == ("per-vu-iterations", 4, 5, 120)
    flow = (await client.get(f"{API}/{campaign_id}/report")).json()["flow"]
    assert flow["verdict"] == "PASS" and flow["completed"] == 20 and len(flow["steps"]) == 4
    # The secret input never leaves the coordinator through the API.
    paths = ("", "/specs", "/messages", "/draft", "/events", "/group", "/report", "/evidence", "/estimate",
             "/feedback", "/stop-decisions", "/deployments", "/planning", "/history", "/experiments",
             "/policy-decisions")
    for path in paths:
        response = await client.get(f"{API}/{campaign_id}{path}")
        assert response.status_code == 200 and "s3cret-pass" not in response.text, path
    assert detail["spec"]["flow"]["inputs"][1]["value"] == "••••••"


async def test_user_flow_that_breaks_reports_the_failing_step(client, runner, app):
    app.state.gateway.stubs.failing_flow_steps = {3: "HTTP 401"}
    campaign_id = await _create(client, intent="", spec=FLOW_REQUEST)
    await _approve(client, runner, campaign_id)
    await runner.run_until_idle()
    detail = await _get(client, campaign_id)
    report = (await client.get(f"{API}/{campaign_id}/report")).json()
    assert detail["status"] == "FINISHED" and report["flow"]["verdict"] == "FAIL"
    assert "breaks at step 4 (See my ratings): HTTP 401" in report["flow"]["summary"]
    assert report["findings"] == [report["flow"]["summary"]]
