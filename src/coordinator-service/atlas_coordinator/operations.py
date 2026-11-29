"""Catalog of every internal call the coordinator makes (docs/design/api.md, "Internal service APIs").

One row per operation: which service, HTTP method and route, request and reply message, timeout, retries, and how
the idempotency key is built. Changing a route, a timeout or a message type is a one-line edit here.

The Request Understanding Agent, Request Validator, Provisioning Agent and Worker, Planning Agent and Executor
currently expose typed Python methods; their HTTP routes below are the coordinator's proposal for the service
bootstraps. `reply` is a model class or, for a discriminated union such as PlanningResult, the union type.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from atlas_coordinator import messages as m
from atlas_coordinator.util import dig

KeyFn = Callable[[dict[str, Any], dict[str, str]], str | None]


@dataclass(frozen=True)
class Operation:
    name: str
    service: Literal["agents", "harness"]
    method: Literal["GET", "POST", "DELETE"]
    path: str  # may contain {placeholders} filled from path_params
    request: type[BaseModel] | None
    reply: Any  # a model class, a union type (validated with a TypeAdapter) or None
    timeout_seconds: float
    retries: int = 2
    idempotency_key: KeyFn | None = None


def _paths(*paths: str) -> KeyFn:
    """Idempotency key from dotted paths in the body or path params, joined with ':'."""
    return lambda body, params: ":".join(str(dig(body, p) or params.get(p.split(".")[-1]) or "") for p in paths)


_AGENT_TIMEOUT = 45.0
# Agents that may call Gemini: free-tier answers can be slow and agents-service backs off on rate limits (429), so
# wait long and resend at most once (each resend is another model call against the free quota).
_MODEL_TIMEOUT = 300.0
_HARNESS_TIMEOUT = 10.0
_DEPLOY_TIMEOUT = 900.0  # 10s lock + 240s operation + 600s Git clone and build + up to 10s failure inspection

OPERATIONS: dict[str, Operation] = {
    op.name: op
    for op in [
        # --- agents-service ---
        # RequestUnderstandingAgent.understand(CampaignRequest) -> RequestUnderstandingResult   (Jiaqing / Remi)
        Operation(
            "request_understanding",
            "agents",
            "POST",
            "/internal/v1/request-understanding",
            m.CampaignRequest,
            m.RequestUnderstandingResult,
            _MODEL_TIMEOUT,
            retries=1,
            idempotency_key=_paths("request_id"),
        ),
        # ExperimentPlanningAgent.plan(PlanningContext) -> PlanningResult (PROPOSE | STOP | FAILED)   (Lareina)
        Operation(
            "planning",
            "agents",
            "POST",
            "/internal/v1/planning",
            m.PlanningContext,
            m.PlanningResult,
            _MODEL_TIMEOUT,
            retries=1,
            idempotency_key=_paths("campaign_id", "iteration"),
        ),
        # ProvisioningAgent.propose(ProvisioningContext) -> ProvisioningResult   (Akul)
        Operation(
            "provisioning",
            "agents",
            "POST",
            "/internal/v1/provisioning",
            m.ProvisioningContext,
            m.ProvisioningResult,
            _MODEL_TIMEOUT,
            retries=1,
            idempotency_key=_paths("campaign_id", "deployment_id"),
        ),
        Operation(
            "analysis",
            "agents",
            "POST",
            "/internal/v1/analysis",
            m.AnalysisRequest,
            m.AnalysisReply,
            _MODEL_TIMEOUT,
            retries=0,
        ),
        # FlowDraftingAgent.draft(FlowDraftRequest) -> FlowDraftResult   (Saumya). Not resent: the agent makes at
        # most two model calls itself, and a resend would spend more of the free quota.
        Operation(
            "flow_drafting",
            "agents",
            "POST",
            "/internal/v1/flow-drafting",
            m.FlowDraftRequest,
            m.FlowDraftResult,
            _MODEL_TIMEOUT,
            retries=0,
        ),
        # --- harness-service ---
        # RequestValidator.validate(request_id, user_id, specs, total_budget_usd) -> CampaignValidationResult (Remi)
        Operation(
            "request_validation",
            "harness",
            "POST",
            "/internal/v1/request-validation",
            m.ValidationRequest,
            m.CampaignValidationResult,
            _HARNESS_TIMEOUT,
        ),
        Operation(
            "policy_decision",
            "harness",
            "POST",
            "/internal/v1/policy/decisions",
            m.PolicyRequest,
            m.PolicyReply,
            _HARNESS_TIMEOUT,
            idempotency_key=_paths("experiment_id", "attempt"),
        ),
        # ProvisioningWorker.authorize(context, proposal) -> AuthorizedProvisioning; 422 when rejected   (Akul)
        Operation(
            "authorize_provisioning",
            "harness",
            "POST",
            "/internal/v1/provisioning/authorize",
            m.AuthorizeProvisioningRequest,
            m.AuthorizedProvisioning,
            _HARNESS_TIMEOUT,
            retries=1,
        ),
        # ProvisioningWorker.deploy(AuthorizedProvisioning) -> ProvisioningWorkerResult (waits for readiness)
        Operation(
            "deploy",
            "harness",
            "POST",
            "/internal/v1/deployments",
            m.AuthorizedProvisioning,
            m.ProvisioningWorkerResult,
            _DEPLOY_TIMEOUT,
            retries=1,
            idempotency_key=_paths("context.campaign_id", "context.deployment_id"),
        ),
        # Running endpoint: the harness checks the allowlist and health, then records it as an "external" READY
        # deployment (FAILED when not allowed or unhealthy). Status and cleanup use the deployment operations.
        Operation(
            "register_endpoint",
            "harness",
            "POST",
            "/internal/v1/endpoints",
            m.ProvisioningContext,
            m.ProvisioningWorkerResult,
            30.0,
            retries=1,
            idempotency_key=_paths("campaign_id", "deployment_id"),
        ),
        Operation("allowed_endpoints", "harness", "GET", "/internal/v1/endpoints", None, None, _HARNESS_TIMEOUT),
        # The endpoint allowlist with each entry's source, and an administrator's changes (admin API only).
        Operation("endpoint_allowlist", "harness", "GET", "/internal/v1/endpoint-allowlist", None, None,
                  _HARNESS_TIMEOUT),
        Operation("add_allowed_endpoint", "harness", "POST", "/internal/v1/endpoint-allowlist",
                  m.AddAllowedEndpoint, m.AllowlistEntry, _HARNESS_TIMEOUT, retries=0),
        Operation("remove_allowed_endpoint", "harness", "POST", "/internal/v1/endpoint-allowlist/remove",
                  m.RemoveAllowedEndpoint, None, _HARNESS_TIMEOUT, retries=0),
        # ProvisioningWorker.get_status(campaign_id, deployment_id) / cleanup(campaign_id, deployment_id)
        Operation(
            "get_deployment",
            "harness",
            "GET",
            "/internal/v1/deployments/{campaign_id}/{deployment_id}",
            None,
            m.ProvisioningWorkerResult,
            _HARNESS_TIMEOUT,
        ),
        Operation(
            "delete_deployment",
            "harness",
            "DELETE",
            "/internal/v1/deployments/{campaign_id}/{deployment_id}",
            None,
            m.ProvisioningWorkerResult,
            90.0,
        ),
        # Executor.submit(ExecutionInput, idempotency_key) -> ExecutionHandle   (Lareina)
        Operation(
            "submit_run",
            "harness",
            "POST",
            "/internal/v1/runs",
            m.ExecutionInput,
            m.ExecutionHandle,
            _HARNESS_TIMEOUT,
            idempotency_key=_paths("run_id"),
        ),
        # Executor.get_record(run_id) -> ExecutionRecord (status, timings, RawExecutionResults once final)
        Operation("get_run", "harness", "GET", "/internal/v1/runs/{run_id}", None, m.ExecutionRecord, _HARNESS_TIMEOUT),
        # Executor.cancel(run_id, reason) -> CancellationReceipt
        Operation(
            "cancel_run",
            "harness",
            "POST",
            "/internal/v1/runs/{run_id}/cancel",
            m.CancelRequest,
            m.CancellationReceipt,
            _HARNESS_TIMEOUT,
            idempotency_key=_paths("run_id"),
        ),
        Operation(
            "process_evidence",
            "harness",
            "POST",
            "/internal/v1/evidence",
            m.EvidenceRequest,
            m.EvidenceReply,
            30.0,
            idempotency_key=_paths("experiment_id", "run_id"),
        ),
        Operation(
            "cleanup_orphans",
            "harness",
            "POST",
            "/internal/v1/cleanup/orphans",
            m.OrphanCleanupRequest,
            m.OrphanCleanupReply,
            90.0,
            retries=0,
        ),
    ]
}


def get_operation(name: str) -> Operation:
    try:
        return OPERATIONS[name]
    except KeyError:
        raise KeyError(f"unknown operation {name!r}; add it to atlas_coordinator/operations.py") from None
