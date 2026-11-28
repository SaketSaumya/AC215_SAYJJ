"""Built-in stand-ins for agents-service and harness-service.

They return deterministic replies so the coordinator (and the frontend) can run whole campaigns before the real
services are reachable over HTTP. Replies for agreed contracts (request understanding, request validation,
provisioning, planning, execution) are built with the shared atlas_contracts models, so they match what Remi's,
Akul's and Lareina's components return. Draft replies (policy, evidence, analysis) follow messages.py.

Edit a handler (`_<operation>`) to try a different reply. The simulated service under test reaches its latency SLO
limit at SIMULATED_CAPACITY_RPS.
"""

import re
from typing import Any

from atlas_contracts.campaign import CampaignSpec, UserFlow
from atlas_contracts.compose import bundle_hash, deployment_names, names_for_ids
from atlas_contracts.endpoints import allowed_origins, endpoint_origin
from atlas_contracts.execution import (
    TERMINAL_STATUSES,
    CancellationReceipt,
    ExecutionArtifacts,
    ExecutionHandle,
    ExecutionInput,
    ExecutionRecord,
    ExecutionStatus,
    RawExecutionResults,
)
from atlas_contracts.experiment import ExperimentSpec, LoadProfile
from atlas_contracts.flow_draft import FlowDraftResult, FlowDraftStatus
from atlas_contracts.planning import ExperimentSummary, Justification, PlanningContext, ProposeResult, StopResult
from atlas_contracts.provisioning import (
    AuthorizedProvisioning,
    DeploymentStatus,
    ProvisioningContext,
    ProvisioningResult,
    ProvisioningStatus,
    ProvisioningWorkerResult,
)
from atlas_contracts.request import (
    MAX_CLARIFICATION_ROUNDS,
    CampaignValidationResult,
    FieldSource,
    IssueCode,
    RequestDraft,
    RequestUnderstandingResult,
    UnderstandingStatus,
    ValidationIssue,
    ValidationStatus,
)

from atlas_coordinator.util import deep_merge, dig, new_id, utcnow

SIMULATED_CAPACITY_RPS = 320.0
CAPACITY_PRECISION = 0.10  # the stub planner stops once the capacity interval is this narrow
DEFAULT_IMAGE = "ghcr.io/grafana/quickpizza-local:latest"
IMAGE_PATTERN = re.compile(r"\b[\w.-]+(?:/[\w.-]+)+:[\w.-]+\b")
URL_PATTERN = re.compile(r"https?://[^\s,]+")

DEFAULT_TARGET = {"type": "docker_image", "image": DEFAULT_IMAGE, "port": 3333, "health_path": "/"}
# One campaign without its target, shaped like atlas_contracts.campaign.CampaignSpec
DEFAULT_CAMPAIGN: dict[str, Any] = {
    "objective": {"type": "capacity_estimation"},
    "slo": {"p95_latency_ms": 300, "max_error_rate": 0.01},
    "workload": {"method": "POST", "path": "/api/pizza"},
    "constraints": {
        "budget": {"max_experiments": 8, "max_total_runtime_sec": 1800, "max_cost_usd": 2.5},
        "execution": {"max_rps": 1000, "max_concurrency": 200, "max_experiment_duration_sec": 120},
    },
}
DEFAULT_SPEC: dict[str, Any] = {"target": DEFAULT_TARGET, **DEFAULT_CAMPAIGN}


class StubServices:
    def __init__(self) -> None:
        self.deployments: dict[tuple[str, str], dict[str, Any]] = {}  # live deployments by (campaign, deployment)
        self.runs: dict[str, dict[str, Any]] = {}
        self.calls: list[str] = []  # operation names, in order (handy in tests)
        self.failing_flow_steps: dict[int, str] = {}  # stub flow failures by step index (tests set it)
        self.added_endpoints: list[dict[str, Any]] = []  # allowlist entries an administrator added

    async def handle(self, name: str, body: dict[str, Any], params: dict[str, str]) -> Any:
        self.calls.append(name)
        handler = getattr(self, f"_{name}", None)
        if handler is None:
            raise NotImplementedError(f"no stub for operation {name!r}; add _{name} to clients/stubs.py")
        return handler(body, params)

    # --- agents-service: Flow Drafting (contract: atlas_contracts.flow_draft) ------------------------------------

    def _flow_drafting(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        """One GET step on the first path in the document (path parameters filled with 1), with the user's inputs.
        A repair returns the tried flow unchanged, with a note."""
        inputs = [{"name": i["name"], "value": "", "secret": i.get("secret", False)} for i in body.get("inputs") or []]
        if body.get("current_flow"):
            return FlowDraftResult(status=FlowDraftStatus.DRAFTED, flow=UserFlow.model_validate(body["current_flow"]),
                                   notes=["Stub agent: the flow was not changed."]).model_dump(mode="json")
        match = re.search(r"[\"']?(/[A-Za-z0-9_{}./-]*)[\"']?\s*:", body.get("api_document") or "")
        path = re.sub(r"\{[^}]*\}", "1", match.group(1)) if match else "/"
        flow = UserFlow(name="Drafted flow", inputs=inputs,
                        steps=[{"name": "Open the first documented path", "method": "GET", "path": path}])
        return FlowDraftResult(status=FlowDraftStatus.DRAFTED, flow=flow, step_notes=[f"GET {path}"],
                               notes=["Stub agent: a one-step flow."]).model_dump(mode="json")

    # --- agents-service: Request Understanding (contract: atlas_contracts.request) -------------------------------

    def _request_understanding(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        draft = body.get("draft") or {}
        given = body.get("spec") or {}
        intent = body.get("intent") or ""
        target = deep_merge(draft.get("target") or {}, given.get("target"))
        if not target:
            if (url := URL_PATTERN.search(intent)) is not None:
                target = {"type": "endpoint", "url": url.group(0)}
            elif (image := IMAGE_PATTERN.search(intent)) is not None:
                target = {"type": "docker_image", "image": image.group(0), "port": 3333, "health_path": "/"}
            elif "quickpizza" in intent.lower():
                target = dict(DEFAULT_TARGET)
        partial_specs = given.get("specs") or draft.get("specs") or [{}]
        round_no = int(draft.get("round", 0)) + 1
        if not target:
            if round_no > MAX_CLARIFICATION_ROUNDS:
                return _dump(
                    RequestUnderstandingResult(
                        request_id=body["request_id"],
                        status=UnderstandingStatus.UNSUPPORTED,
                        reason="please resubmit a complete request",
                    )
                )
            question = "Which Docker image (and port) or endpoint URL should ATLAS test?"
            new_draft = RequestDraft(
                session_id=body["session_id"],
                specs=partial_specs,
                missing_fields=["target"],
                questions=[question],
                round=round_no,
            )
            return _dump(
                RequestUnderstandingResult(
                    request_id=body["request_id"],
                    status=UnderstandingStatus.INCOMPLETE,
                    missing_fields=["target"],
                    clarification_questions=[question],
                    draft=new_draft,
                )
            )
        specs = [
            CampaignSpec.model_validate({"target": target, **deep_merge(DEFAULT_CAMPAIGN, partial)})
            for partial in partial_specs
        ]
        sources = {f"target.{k}": FieldSource.USER for k in target}
        sources.update(
            {
                f"specs[{i}].{path}": FieldSource.DEFAULT
                for i in range(len(specs))
                for path in ("constraints.budget.max_cost_usd", "constraints.execution.max_rps")
            }
        )
        total = round(sum(s.constraints.budget.max_cost_usd for s in specs), 2)
        return _dump(
            RequestUnderstandingResult(
                request_id=body["request_id"],
                status=UnderstandingStatus.RESOLVED,
                specs=specs,
                total_budget_usd=total,
                field_sources=sources,
            )
        )

    # --- harness-service: Request Validator (contract: atlas_contracts.request) ----------------------------------

    def _request_validation(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        specs, issues = [], []
        for i, raw in enumerate(body.get("specs") or []):
            spec = CampaignSpec.model_validate(raw)
            specs.append(spec)
            if spec.objective.type.value == "capacity_estimation" and spec.slo.is_empty():
                issues.append(
                    ValidationIssue(
                        field=f"specs[{i}].slo",
                        code=IssueCode.SLO_REQUIRED,
                        message="capacity estimation needs at least one SLO",
                    )
                )
            if spec.target.type.value == "git_repo":
                issues.append(
                    ValidationIssue(
                        field="target.type",
                        code=IssueCode.TARGET_UNSUPPORTED,
                        message="git repositories are not supported yet",
                    )
                )
        status = CampaignValidationResult.status_for(issues)
        return _dump(
            CampaignValidationResult(
                request_id=body["request_id"],
                status=status,
                specs=specs if status is ValidationStatus.ACCEPTED else [],
                issues=issues,
            )
        )

    # --- agents-service: Provisioning Agent (contract: atlas_contracts.provisioning) -----------------------------

    def _provisioning(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        context = ProvisioningContext.model_validate(body)
        project, service = deployment_names(context)
        compose_yaml = (
            f"name: {project}\nservices:\n  {service}:\n    image: {context.campaign.target.image}\n"
            f"    cpus: '{context.service.cpu}'\n    mem_limit: {context.service.memory_mb}m\n"
        )
        return _dump(
            ProvisioningResult(
                campaign_id=context.campaign_id,
                deployment_id=context.deployment_id,
                status=ProvisioningStatus.PROPOSE,
                compose_yaml=compose_yaml,
                service_name=service,
            )
        )

    # --- harness-service: Provisioning Worker (contract: atlas_contracts.provisioning) ---------------------------

    def _authorize_provisioning(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        context = ProvisioningContext.model_validate(body["context"])
        proposal = ProvisioningResult.model_validate(body["proposal"])
        if proposal.status != ProvisioningStatus.PROPOSE or proposal.service_name != deployment_names(context)[1]:
            from atlas_coordinator.clients.http import ServiceCallError  # local import avoids a cycle

            raise ServiceCallError(
                "authorize_provisioning",
                "HTTP 422",
                status=422,
                detail="Proposal identity does not match the coordinator context",
            )
        return _dump(
            AuthorizedProvisioning(
                context=context, compose_yaml=proposal.compose_yaml, bundle_sha256=bundle_hash(proposal.compose_yaml)
            )
        )

    def _deploy(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        authorized = AuthorizedProvisioning.model_validate(body)
        context = authorized.context
        key = (context.campaign_id, context.deployment_id)
        self.deployments[key] = {"context": context, "status": DeploymentStatus.DEPLOYING}
        return self._worker_result(*key, DeploymentStatus.DEPLOYING)

    allowed = ("http://quickpizza:3333",)

    def _register_endpoint(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        context = ProvisioningContext.model_validate(body)
        project, service = names_for_ids(context.campaign_id, context.deployment_id)
        origin = endpoint_origin(context.campaign.target.url or "")
        allowed = origin in allowed_origins(self.allowed)
        self.deployments[(context.campaign_id, context.deployment_id)] = {"context": context, "external": True}
        return _dump(ProvisioningWorkerResult(
            campaign_id=context.campaign_id, deployment_id=context.deployment_id, project_name=project,
            service_name=service, backend="external",
            status=DeploymentStatus.READY if allowed else DeploymentStatus.FAILED,
            service_endpoint=origin if allowed else None, host_endpoint=origin if allowed else None,
            reason=None if allowed else "the endpoint is not on the platform's allowlist; ask an administrator",
        ))

    def _allowed_endpoints(self, _: dict[str, Any], __: dict[str, str]) -> dict[str, Any]:
        return {"items": list(self.allowed)}

    # The allowlist as administrators manage it. `allowed` is the whole list; entries not in added_endpoints stand
    # for ATLAS_ALLOWED_ENDPOINTS (configured, not removable here).
    allowlist_editable = True

    def _configured(self) -> list[str]:
        added = {e["origin"] for e in self.added_endpoints}
        return [o for o in self.allowed if o not in added]

    def _allowlist_error(self, name: str, status: int, message: str):
        from atlas_coordinator.clients.http import ServiceCallError
        return ServiceCallError(name, f"HTTP {status}", status=status, detail={"detail": message})

    def _endpoint_allowlist(self, _: dict[str, Any], __: dict[str, str]) -> dict[str, Any]:
        configured = [{"origin": o, "source": "config", "note": ""} for o in self._configured()]
        added = [{**e, "source": "admin"} for e in self.added_endpoints]
        return {"editable": self.allowlist_editable, "items": configured + added}

    def _add_allowed_endpoint(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        if not self.allowlist_editable:
            raise self._allowlist_error("add_allowed_endpoint", 403, "the allowlist is managed in the configuration")
        try:
            origin = endpoint_origin(body["url"])
        except ValueError as exc:
            raise self._allowlist_error("add_allowed_endpoint", 422, str(exc)) from exc
        if origin in self.allowed:
            raise self._allowlist_error("add_allowed_endpoint", 422, f"{origin} is already allowed")
        entry = {"origin": origin, "note": body.get("note", ""), "added_by": body["added_by"],
                 "added_at": "2026-01-01T00:00:00+00:00"}
        self.added_endpoints.append(entry)
        self.allowed = (*self.allowed, origin)
        return {**entry, "source": "admin"}

    def _remove_allowed_endpoint(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        if not self.allowlist_editable:
            raise self._allowlist_error("remove_allowed_endpoint", 403, "the allowlist is managed in the configuration")
        try:
            origin = endpoint_origin(body["origin"])
        except ValueError as exc:
            raise self._allowlist_error("remove_allowed_endpoint", 422, str(exc)) from exc
        if origin in self._configured():
            raise self._allowlist_error("remove_allowed_endpoint", 422, f"{origin} is set in the configuration")
        if not any(e["origin"] == origin for e in self.added_endpoints):
            raise self._allowlist_error("remove_allowed_endpoint", 422, f"{origin} is not on the allowlist")
        self.added_endpoints = [e for e in self.added_endpoints if e["origin"] != origin]
        self.allowed = tuple(o for o in self.allowed if o != origin)
        return {"removed": origin}

    def _get_deployment(self, _: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        key = (params["campaign_id"], params["deployment_id"])
        record = self.deployments.get(key)
        if record is None:
            from atlas_coordinator.clients.http import ServiceCallError
            raise ServiceCallError("get_deployment", "unknown deployment", status=404)
        record["status"] = DeploymentStatus.READY  # ready on the first status check
        return self._worker_result(*key, DeploymentStatus.READY)

    def _delete_deployment(self, _: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        key = (params["campaign_id"], params["deployment_id"])
        self.deployments.pop(key, None)
        return self._worker_result(*key, DeploymentStatus.DELETED)

    def _worker_result(
        self, campaign_id: str, deployment_id: str, status: DeploymentStatus, reason: str | None = None
    ) -> dict[str, Any]:
        project, service = names_for_ids(campaign_id, deployment_id)
        ready = status == DeploymentStatus.READY
        port = 3333
        record = self.deployments.get((campaign_id, deployment_id))
        if record is not None and record["context"].campaign.target.port:
            port = record["context"].campaign.target.port
        return _dump(
            ProvisioningWorkerResult(
                campaign_id=campaign_id,
                deployment_id=deployment_id,
                status=status,
                project_name=project,
                service_name=service,
                container_ids=(
                    [f"stub-{project}"] if status in (DeploymentStatus.READY, DeploymentStatus.DEPLOYING) else []
                ),
                service_endpoint=f"http://{service}:{port}" if ready else None,
                host_endpoint="http://127.0.0.1:49152" if ready else None,
                reason=reason or ("stub failure" if status == DeploymentStatus.FAILED else None),
            )
        )

    # --- agents-service: Planning Agent (contract: atlas_contracts.planning) --------------------------------------

    def _planning(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        """Bisection over the request rate, using context.history (read by the coordinator from the evidence store)."""
        context = PlanningContext.model_validate(body)
        spec = context.campaign_spec
        execution = spec.constraints.execution
        history = context.history
        passes, fails = _bounds(history)
        fixed_rps = spec.workload.target_rps
        objective = getattr(spec.objective.type, "value", spec.objective.type)
        if context.remaining_budget.experiments == 0:
            return _stop("BUDGET_EXHAUSTED", "no experiments left in the budget")
        if objective == "performance_characterization" and fixed_rps:
            if history:
                return _stop("OBJECTIVE_REACHED", f"measured at the requested {fixed_rps} rps")
            rate = fixed_rps
        elif passes and fails:
            low, high = max(passes), min(fails)
            if (high - low) / low <= CAPACITY_PRECISION:
                return _stop("OBJECTIVE_REACHED", f"capacity between {low:g} and {high:g} rps")
            rate = round((low + high) / 2)
        elif passes:
            rate = round(max(passes) * 2)
        elif fails:
            rate = max(1, round(min(fails) / 2))
        else:
            rate = 100
        if rate > (execution.max_rps or 1000):
            return _stop("NO_FEASIBLE_EXPERIMENT", f"next rate {rate} rps exceeds max_rps {execution.max_rps}")
        max_vus = execution.max_concurrency or 200
        proposal = ExperimentSpec(
            load=LoadProfile(
                rate_rps=int(rate),  # whole numbers: the contract is strict about ints
                duration_seconds=int(min(60, execution.max_experiment_duration_sec or 60)),
                warmup_seconds=10,
                pre_allocated_vus=min(50, max_vus),
                max_vus=max_vus,
            ),
            hypothesis=f"latency stays within the SLO at {int(rate)} rps",
        )
        rationale = f"bisection: passes={sorted(passes)} fails={sorted(fails)}"
        return _dump(ProposeResult(proposal=proposal, justification=Justification(rationale=rationale)))

    def _analysis(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        evidence = body.get("latest_evidence") or {}
        rate = evidence.get("offered_rps")
        verdict = "within" if all(s.get("status") == "PASS" for s in evidence.get("slo_results") or []) else "beyond"
        experiment_id = evidence.get("experiment_id")
        return {
            "feedback": {
                "findings": [f"At {rate} rps the service is {verdict} its SLO."],
                "hypotheses": ["Latency grows sharply once CPU saturates (unverified)."],
                "recommendations": ["Narrow the interval between the highest passing and lowest failing rate."],
            },
            "referenced_experiment_ids": [experiment_id] if experiment_id else [],
            "uncertainties": ["Single run per load level; run-to-run noise is not measured."],
            "usage": [_usage("analysis")],
        }

    # --- DRAFT: harness-service policy and evidence; Executor (contract: atlas_contracts.execution) ------------

    def _policy_decision(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        rate = dig(body, "experiment_spec.load.rate_rps", 0)
        max_rps = dig(body, "campaign_spec.constraints.execution.max_rps", 1000)
        if rate > max_rps:
            return {
                "status": "REJECTED",
                "reason": f"rate {rate} exceeds max_rps {max_rps}",
                "violations": ["execution.max_rps"],
            }
        return {
            "status": "APPROVED",
            "authorized_plan": {
                "experiment_id": body.get("experiment_id"),
                "run_id": new_id(),
                "experiment_spec": body.get("experiment_spec"),
                "authorization": {"decision_id": new_id(), "policy_version": "stub-1", "deadline_seconds": 150},
            },
        }

    def _submit_run(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        request = ExecutionInput.model_validate(body)
        self.runs.setdefault(
            request.run_id, {"request": request, "status": ExecutionStatus.SUBMITTED, "created_at": utcnow()}
        )
        return _dump(
            ExecutionHandle(campaign_id=request.campaign_id, experiment_id=request.experiment_id, run_id=request.run_id)
        )

    def _get_run(self, _: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        run = self.runs.get(params["run_id"])
        if run is None:
            from atlas_coordinator.clients.http import ServiceCallError  # local import avoids a cycle

            raise ServiceCallError("get_run", "HTTP 404", status=404, detail="unknown run")
        if run["status"] not in TERMINAL_STATUSES:  # the stub run finishes on the first status check
            run.update(
                status=ExecutionStatus.SUCCEEDED,
                started_at=run["created_at"],
                finished_at=utcnow(),
                result=RawExecutionResults(
                    exit_code=0, artifacts=ExecutionArtifacts(summary=f"stub://runs/{params['run_id']}/summary.json")
                ),
            )
        return _dump(
            ExecutionRecord(
                request=run["request"],
                status=run["status"],
                created_at=run["created_at"],
                started_at=run.get("started_at"),
                finished_at=run.get("finished_at"),
                container_id=f"stub-k6-{params['run_id'][:8]}",
                result=run.get("result"),
                reason=run.get("reason"),
            )
        )

    def _cancel_run(self, body: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        now = utcnow()
        run = self.runs.get(params["run_id"])
        if run is not None and run["status"] not in TERMINAL_STATUSES:
            run.update(
                status=ExecutionStatus.CANCELLED,
                started_at=run.get("started_at") or run["created_at"],
                finished_at=now,
                reason=body.get("reason"),
            )
        status = run["status"] if run is not None else ExecutionStatus.CANCELLED
        return _dump(CancellationReceipt(run_id=params["run_id"], status=status, requested_at=now))

    def _flow_evidence(self, body: dict[str, Any]) -> dict[str, Any]:
        flow = dig(body, "campaign_spec.flow", {}) or {}
        run = flow.get("run") or {}
        journeys = int(run.get("users", 1)) * int(run.get("journeys_per_user", 1))
        broken = min(self.failing_flow_steps, default=None)
        steps = []
        for i, step in enumerate(flow.get("steps") or []):
            reached = journeys if broken is None or i <= broken else 0
            failed = reached if i == broken else 0
            failures = [{"reason": self.failing_flow_steps[i], "count": failed, "sample": None}] if failed else []
            steps.append({"index": i, "name": step.get("name"), "method": step.get("method"), "path": step.get("path"),
                          "ok": reached - failed, "failed": failed, "failures": failures,
                          "p50_ms": 12.0, "p95_ms": 30.0})
        completed = 0 if broken is not None else journeys
        threshold = float(run.get("pass_threshold", 1.0))
        summary = (f"All {journeys} journeys completed." if broken is None else
                   f"0/{journeys} journeys completed. The journey breaks at step {broken + 1} "
                   f"({steps[broken]['name']}): {self.failing_flow_steps[broken]} in {journeys} journey(s).")
        return {
            "experiment_id": body.get("experiment_id"), "run_id": body.get("run_id"),
            "execution_status": (body.get("execution_result") or {}).get("status"),
            "quality": {"status": "VALID", "issues": []}, "slo_results": [], "offered_rps": None,
            "achieved_rps": None, "metrics": [],
            "flow": {"name": flow.get("name"), "journeys": journeys, "planned_journeys": journeys,
                     "completed": completed, "completion_rate": completed / journeys if journeys else None,
                     "pass_threshold": threshold, "verdict": "PASS" if completed >= threshold * journeys else "FAIL",
                     "summary": summary, "steps": steps},
        }

    def _process_evidence(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        if dig(body, "experiment_spec.load.executor") == "per-vu-iterations":
            return self._flow_evidence(body)
        result = body.get("execution_result") or {}
        rate = float(dig(body, "experiment_spec.load.rate_rps", 0) or 0)
        over = max(0.0, rate - SIMULATED_CAPACITY_RPS)
        observed = {
            "p95_latency_ms": 80.0 + over * 50,
            "p99_latency_ms": 110.0 + over * 60,
            "max_error_rate": min(1.0, over / 1000),
        }
        slo = dig(body, "campaign_spec.slo", {}) or {}
        slo_results = [
            {
                "slo": name,
                "limit": limit,
                "observed": observed[name],
                "status": "PASS" if observed[name] <= limit else "FAIL",
            }
            for name, limit in slo.items()
            if limit is not None and name in observed
        ]
        return {
            "experiment_id": body.get("experiment_id"),
            "run_id": body.get("run_id"),
            "execution_status": result.get("status"),
            "quality": {"status": "VALID", "issues": []},
            "slo_results": slo_results,
            "offered_rps": rate,
            "achieved_rps": min(rate, SIMULATED_CAPACITY_RPS * 1.1),
            "metrics": [{"name": "LATENCY", "type": "p95", "value": observed["p95_latency_ms"], "unit": "ms"}],
        }

    def _cleanup_orphans(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        return {"deleted": 0}


def _dump(model: Any) -> dict[str, Any]:
    return model.model_dump(mode="json")


def _bounds(history: list[ExperimentSummary]) -> tuple[list[float], list[float]]:
    """Highest passing and lowest failing rates come from these lists (valid measurements only)."""
    passes, fails = [], []
    for item in history:
        if item.quality not in ("VALID", "PARTIAL") or item.offered_rps is None or item.slo_passed is None:
            continue
        (passes if item.slo_passed else fails).append(float(item.offered_rps))
    return passes, fails


def _stop(reason: str, rationale: str) -> dict[str, Any]:
    return _dump(StopResult(reason=reason, justification=Justification(rationale=rationale)))


def _usage(agent: str) -> dict[str, Any]:
    return {"agent": agent, "model": "stub", "input_tokens": 0, "output_tokens": 0}
