"""Built-in stand-ins for agents-service and harness-service.

They return deterministic replies so the coordinator (and the frontend) can run whole campaigns before the real
services are reachable over HTTP. Replies for agreed contracts (request understanding, request validation,
provisioning) are built with the shared atlas_contracts models, so they match what Remi's and Akul's components
return. Draft replies (planning, policy, runs, evidence, analysis) follow messages.py.

Edit a handler (`_<operation>`) to try a different reply. The simulated service under test reaches its latency SLO
limit at SIMULATED_CAPACITY_RPS.
"""

import copy
import re
from typing import Any

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.compose import bundle_hash, deployment_names, names_for_ids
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

from atlas_coordinator.util import deep_merge, dig, new_id

SIMULATED_CAPACITY_RPS = 320.0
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

    async def handle(self, name: str, body: dict[str, Any], params: dict[str, str]) -> Any:
        self.calls.append(name)
        handler = getattr(self, f"_{name}", None)
        if handler is None:
            raise NotImplementedError(f"no stub for operation {name!r}; add _{name} to clients/stubs.py")
        return handler(body, params)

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

    def _get_deployment(self, _: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        key = (params["campaign_id"], params["deployment_id"])
        record = self.deployments.get(key)
        if record is None:
            return self._worker_result(*key, DeploymentStatus.FAILED, reason="unknown deployment")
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

    # --- DRAFT: agents-service planning and analysis -----------------------------------------------------------

    def _planning(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
        campaign = body.get("campaign") or {}
        spec = campaign.get("spec") or {}
        precision = dig(campaign, "stop_rules.capacity_precision", 0.10)
        max_rps = dig(spec, "constraints.execution.max_rps", 1000)
        duration = min(60, dig(spec, "constraints.execution.max_experiment_duration_sec", 60))
        fixed_rps = dig(spec, "workload.target_rps")
        passes, fails = _bounds(campaign.get("history") or [])
        if dig(spec, "objective.type") == "performance_characterization" and fixed_rps:
            if campaign.get("history"):
                return _stop("OBJECTIVE_REACHED", f"measured at the requested {fixed_rps} rps")
            rate = fixed_rps
        elif passes and fails:
            low, high = max(passes), min(fails)
            if (high - low) / low <= precision:
                return _stop("OBJECTIVE_REACHED", f"capacity between {low:g} and {high:g} rps")
            rate = round((low + high) / 2)
        elif passes:
            rate = max(passes) * 2
        elif fails:
            rate = round(min(fails) / 2)
        else:
            rate = 100
        if rate > max_rps:
            return _stop("NO_FEASIBLE_EXPERIMENT", f"next rate {rate} rps exceeds max_rps {max_rps}")
        proposal = {
            "load": {
                "executor": "constant-arrival-rate",
                "rate_rps": rate,
                "duration_seconds": duration,
                "warmup_seconds": 10,
                "pre_allocated_vus": 50,
                "max_vus": 200,
            },
            "hypothesis": f"latency stays within the SLO at {rate} rps",
        }
        justification = {"rationale": f"bisection: passes={sorted(passes)} fails={sorted(fails)}"}
        return {"type": "PROPOSE", "proposal": proposal, "justification": justification, "usage": [_usage("planning")]}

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

    # --- DRAFT: harness-service policy, runs, evidence ---------------------------------------------------------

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
        run_id = body["run_id"]
        self.runs.setdefault(run_id, {**copy.deepcopy(body), "status": "SUBMITTED"})
        return {"run_id": run_id, "status": "SUBMITTED"}

    def _get_run(self, _: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        run = self.runs.get(params["run_id"])
        if run is None:
            return {"run_id": params["run_id"], "status": "FAILED", "result": {"error": "unknown run"}}
        if run["status"] in ("SUBMITTED", "RUNNING"):
            rate = dig(run, "plan.experiment_spec.load.rate_rps", 0)
            run["status"] = "SUCCEEDED"
            run["result"] = {"exit_code": 0, "offered_rps": rate, "k6_summary": {"link": f"stub://{run['run_id']}"}}
        return {"run_id": run["run_id"], "status": run["status"], "result": run.get("result")}

    def _cancel_run(self, _: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
        run = self.runs.setdefault(params["run_id"], {"run_id": params["run_id"]})
        run["status"] = "CANCELLED"
        return {"run_id": params["run_id"], "status": "CANCELLED"}

    def _process_evidence(self, body: dict[str, Any], _: dict[str, str]) -> dict[str, Any]:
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


def _bounds(history: list[dict[str, Any]]) -> tuple[list[float], list[float]]:
    passes, fails = [], []
    for item in history:
        if item.get("quality") not in ("VALID", "PARTIAL") or item.get("offered_rps") is None:
            continue
        (passes if item.get("slo_passed") else fails).append(float(item["offered_rps"]))
    return passes, fails


def _stop(reason: str, rationale: str) -> dict[str, Any]:
    return {"type": "STOP", "reason": reason, "justification": {"rationale": rationale}, "usage": [_usage("planning")]}


def _usage(agent: str) -> dict[str, Any]:
    return {"agent": agent, "model": "stub", "input_tokens": 0, "output_tokens": 0}
