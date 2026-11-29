"""Campaign workflow engine: one step = one handler for the current phase (docs/design/coordinator.md §3).

Handlers mutate the CampaignRecord they are given and return the next phase. They never touch the store: the runner
saves the record and the emitted events after a successful step, so a failed step leaves no partial state behind.
Every call to agents-service or harness-service goes through the gateway (operations.py + messages.py).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from atlas_coordinator import messages as m
from atlas_coordinator.clients.gateway import ServiceGateway
from atlas_coordinator.clients.http import ServiceCallError
from atlas_coordinator.config import Settings
from atlas_coordinator.store.base import DocumentStore
from atlas_contracts.request import COST_PER_SECOND_USD

from atlas_coordinator.util import dig, new_id, short_id, utcnow
from atlas_coordinator.workflow.models import CampaignRecord, ExperimentRecord, RoundState, SpecVersion
from atlas_coordinator.workflow.phases import FINAL_STATUS, Phase, StopReason
from atlas_coordinator.workflow.report import build_report
from atlas_coordinator.workflow.stop import evaluate_stop
from atlas_coordinator.workflow.views import state_view

log = logging.getLogger(__name__)


@dataclass
class StepResult:
    phase: Phase
    delay_seconds: float = 0.0


@dataclass
class StepContext:
    record: CampaignRecord
    events: list[dict[str, Any]] = field(default_factory=list)

    def emit(self, type_: str, message: str, level: str = "info", **data: Any) -> None:
        self.events.append({"type": type_, "level": level, "message": message, "data": data})


Handler = Callable[[StepContext], Awaitable[StepResult]]


class Engine:
    def __init__(
        self, gateway: ServiceGateway, settings: Settings, documents: DocumentStore, clock: Callable = utcnow
    ) -> None:
        self.gateway = gateway
        self.settings = settings
        self.documents = documents  # evidence store: source of the Planning Agent's history
        self.clock = clock
        self.handlers: dict[Phase, Handler] = {
            Phase.UNDERSTANDING: self._understanding,
            Phase.VALIDATING: self._validating,
            Phase.PREPARING: self._preparing,
            Phase.EXECUTING: self._executing,
            Phase.CLEANING_UP: self._cleaning_up,
            Phase.PROCESSING: self._processing,
            Phase.ANALYZING: self._analyzing,
            Phase.EVALUATING: self._evaluating,
            Phase.REPORTING: self._reporting,
        }

    # --- entry points ------------------------------------------------------------------------------------------

    async def step(self, record: CampaignRecord) -> tuple[CampaignRecord, list[dict[str, Any]]]:
        ctx = StepContext(record)
        if record.stop_requested_at and record.phase not in (Phase.CLEANING_UP, Phase.REPORTING, Phase.DONE):
            result = await self._stop_now(ctx)
        else:
            handler = self.handlers.get(record.phase)
            if handler is None:  # waiting phases are not claimed unless a stop is requested
                return record, []
            result = await handler(ctx)
        if result.phase != record.phase:
            ctx.emit("phase.changed", f"{record.phase.value} -> {result.phase.value}", phase=result.phase.value)
        record.phase = result.phase
        record.next_run_at = self.clock() + timedelta(seconds=result.delay_seconds)
        record.updated_at = self.clock()
        return record, ctx.events

    def fail(self, record: CampaignRecord, error: Exception) -> tuple[CampaignRecord, list[dict[str, Any]]]:
        """Unrecoverable error: clean up what exists, then report with FAILURE."""
        ctx = StepContext(record)
        record.last_error = f"{type(error).__name__}: {error}"
        record.stop_reason = record.stop_reason or StopReason.FAILURE
        rnd = record.round
        needs_cleanup = rnd is not None and rnd.deployment_created and not rnd.deployment_cleaned
        record.phase = Phase.CLEANING_UP if needs_cleanup else Phase.REPORTING
        record.next_run_at = self.clock()
        ctx.emit("campaign.error", record.last_error, level="error")
        return record, ctx.events

    # --- helpers -----------------------------------------------------------------------------------------------

    async def _call(self, ctx: StepContext, name: str, payload: Any = None, **kwargs: Any) -> Any:
        reply = await self.gateway.call(name, payload, campaign_id=ctx.record.id, **kwargs)
        usage = getattr(reply, "usage", None)
        if usage:
            ctx.record.agent_calls.extend(usage)
        return reply

    def _reject(self, ctx: StepContext, reason: str) -> StepResult:
        ctx.record.stop_reason = StopReason.REQUEST_REJECTED
        ctx.record.add_message("system", f"Request not accepted: {reason}")
        ctx.emit("request.rejected", reason, level="warning")
        return StepResult(Phase.REPORTING)

    def _experiment(self, record: CampaignRecord) -> ExperimentRecord | None:
        rnd = record.round
        return record.experiments.get(rnd.experiment_id) if rnd and rnd.experiment_id else None

    def _start_round(self, ctx: StepContext) -> RoundState:
        record = ctx.record
        record.iteration += 1
        record.round = RoundState(iteration=record.iteration, service=dict(record.current_service))
        ctx.emit("round.started", f"round {record.iteration} started", iteration=record.iteration)
        return record.round

    def _retry_round(self, ctx: StepContext, reason: str) -> StepResult:
        """Same experiment, new run: both branches again (fresh authorization and a fresh deployment)."""
        record, previous = ctx.record, ctx.record.round
        record.rounds.append(previous)
        record.round = RoundState(
            iteration=previous.iteration,
            attempt=previous.attempt + 1,
            planning="POLICY_CHECK",
            experiment_id=previous.experiment_id,
            service=dict(record.current_service),
        )
        ctx.emit("run.retry", reason, level="warning", attempt=record.round.attempt)
        return StepResult(Phase.PREPARING)

    def _archive_round(self, record: CampaignRecord) -> None:
        if record.round is not None:
            record.rounds.append(record.round)
            record.round = None

    async def _cleanup_deployment(self, ctx: StepContext, rnd: RoundState) -> None:
        if rnd.deployment_created and not rnd.deployment_cleaned:
            params = {"campaign_id": ctx.record.id, "deployment_id": rnd.deployment_id}
            result = await self._call(ctx, "delete_deployment", path_params=params)
            if result is None or result.status != m.DeploymentStatus.DELETED:
                raise ServiceCallError(
                    "delete_deployment", getattr(result, "reason", None) or "cleanup was not confirmed",
                    retryable=True,
                )
            rnd.deployment_cleaned = True
            rnd.deployment = result.model_dump(mode="json")
            ctx.emit(
                "cleanup.done", f"deployment {short_id(rnd.deployment_id)} removed", deployment_id=rnd.deployment_id
            )

    # --- phases ------------------------------------------------------------------------------------------------

    async def _understanding(self, ctx: StepContext) -> StepResult:
        """Request Understanding Agent (Remi): one round with this round's text/JSON and the saved draft."""
        record = ctx.record
        record.understanding_round += 1
        if record.understanding_round > self.settings.max_understanding_rounds:
            return self._reject(ctx, f"no complete request after {self.settings.max_understanding_rounds} rounds")
        last = next((msg for msg in reversed(record.messages) if msg.role == "user"), None)
        intent = None if last is None or last.data.get("structured_only") else last.content
        request = m.CampaignRequest(
            request_id=new_id(),
            user_id=record.owner_id,
            session_id=record.session_id,
            intent=intent or None,
            spec=record.pending_spec,
            upload=record.upload,
            draft=m.RequestDraft.model_validate(record.draft) if record.draft else None,
        )
        reply: m.RequestUnderstandingResult = await self._call(ctx, "request_understanding", request)
        record.pending_spec = None
        if reply.status == m.UnderstandingStatus.RESOLVED:
            specs = [spec.model_dump(mode="json") for spec in reply.specs]
            record.spec_versions.append(
                SpecVersion(
                    version=len(record.spec_versions) + 1,
                    specs=specs,
                    total_budget_usd=reply.total_budget_usd,
                    field_sources={k: getattr(v, "value", v) for k, v in reply.field_sources.items()},
                )
            )
            record.pending_questions = []
            record.draft = reply.draft.model_dump(mode="json") if reply.draft else None
            if not record.title:
                record.title = _title(specs[0])
            ctx.emit("request.resolved", f"request resolved into {len(specs)} campaign spec(s)", campaigns=len(specs))
            return StepResult(Phase.VALIDATING)
        if reply.status == m.UnderstandingStatus.INCOMPLETE:
            record.draft = reply.draft.model_dump(mode="json") if reply.draft else None
            record.pending_questions = list(reply.clarification_questions)
            record.add_message(
                "agent",
                "\n".join(reply.clarification_questions),
                questions=reply.clarification_questions,
                missing_fields=reply.missing_fields,
            )
            ctx.emit("request.incomplete", "more information needed", missing_fields=reply.missing_fields)
            return StepResult(Phase.NEEDS_INPUT)
        return self._reject(ctx, reply.reason or "the request is not supported")

    async def _validating(self, ctx: StepContext) -> StepResult:
        """Request Validator (Remi): all specs of the request at once."""
        record = ctx.record
        version = record.latest_spec
        request = m.ValidationRequest(
            request_id=new_id(), user_id=record.owner_id, specs=version.specs, total_budget_usd=version.total_budget_usd
        )
        reply: m.CampaignValidationResult = await self._call(ctx, "request_validation", request)
        version.validation = reply.model_dump(mode="json")
        if reply.status == m.ValidationStatus.ACCEPTED:
            if reply.specs:
                version.specs = [spec.model_dump(mode="json") for spec in reply.specs]
            ctx.emit("validation.accepted", "request accepted; waiting for approval", spec_version=version.version)
            return StepResult(Phase.AWAITING_APPROVAL)
        issues = [issue.model_dump(mode="json") for issue in reply.issues]
        messages = [f"{i['field']}: {i['message']}" if i.get("field") else i["message"] for i in issues]
        messages = messages or [f"validation returned {reply.status.value}"]
        if reply.status == m.ValidationStatus.BLOCKED:
            # The user's fix goes back through Request Understanding, starting from the resolved specs.
            record.draft = _draft_from(record, version).model_dump(mode="json")
            record.pending_questions = messages
            record.add_message("agent", "\n".join(messages), questions=messages, issues=issues)
            ctx.emit("validation.blocked", "request blocked; asking the user", level="warning", issues=issues)
            return StepResult(Phase.NEEDS_INPUT)
        return self._reject(ctx, "; ".join(messages))

    async def _preparing(self, ctx: StepContext) -> StepResult:
        """Start parallel work, advance both branches, and join when the experiment and the service are ready."""
        record = ctx.record
        if record.spec_value("target.type") not in ("docker_image", "endpoint"):
            # A deployed image or an allowlisted running endpoint; the Executor runs only against a READY deployment.
            reason = "only docker_image and endpoint targets can run"
            record.last_error, record.stop_reason = reason, StopReason.FAILURE
            ctx.emit("campaign.unsupported_target", reason, level="error", target_type=record.spec_value("target.type"))
            return StepResult(Phase.REPORTING)
        if record.round is None:
            # Commit the identity before either branch can perform external work.
            self._start_round(ctx)
            return StepResult(Phase.PREPARING)
        rnd = record.round
        branches = [asyncio.create_task(self._branch_a(ctx, rnd)), asyncio.create_task(self._branch_b(ctx, rnd))]
        try:
            await asyncio.gather(*branches)
        except BaseException:
            # gather alone leaves the sibling running after an error (including during stop/retry).
            for branch in branches:
                branch.cancel()
            await asyncio.gather(*branches, return_exceptions=True)
            raise

        if rnd.planning in ("STOPPED", "FAILED"):
            if rnd.provisioning != "READY":
                rnd.provisioning = "CANCELLED"
            return StepResult(Phase.CLEANING_UP if rnd.deployment_created else Phase.EVALUATING)
        if rnd.provisioning == "FAILED":
            experiment = self._experiment(record)
            if experiment:
                experiment.status = "FAILED"
            record.consecutive_failed_experiments += 1
            ctx.emit("round.failed", "provisioning failed after all attempts", level="error")
            return StepResult(Phase.CLEANING_UP if rnd.deployment_created else Phase.EVALUATING)
        if rnd.planning == "AUTHORIZED" and rnd.provisioning == "READY":
            rnd.joined_at = self.clock()
            ctx.emit("round.joined", "experiment authorized and service ready", endpoint=rnd.service_endpoint)
            return StepResult(Phase.EXECUTING)

        waits = []
        if rnd.planning == "DEFERRED" and rnd.defer_until:
            waits.append(max((rnd.defer_until - self.clock()).total_seconds(), 0.0))
        if rnd.provisioning == "DEPLOYING":
            waits.append(self.settings.readiness_poll_seconds)
        return StepResult(Phase.PREPARING, min(waits) if waits else 0.0)

    async def _branch_a(self, ctx: StepContext, rnd: RoundState) -> None:
        """Branch A: Experiment Planning Agent, then Policy Validator."""
        record = ctx.record
        if rnd.planning == "PLANNING" and record.spec_value("objective.type") == "flow_verification":
            # A user flow is one fixed run of the user's size; there is no load to search, so no planning agent.
            experiment = ExperimentRecord(
                iteration=rnd.iteration, spec=flow_experiment(record.spec),
                justification={"rationale": "user flow: run the journey as the user sized it"},
            )
            record.experiments[experiment.id] = experiment
            rnd.experiment_id, rnd.planning = experiment.id, "POLICY_CHECK"
            run = dig(record.spec, "flow.run", {}) or {}
            ctx.emit("planning.proposed",
                     f"flow run: {run.get('users', 1)} user(s) x {run.get('journeys_per_user', 1)} journey(s)",
                     experiment_id=experiment.id)
        if rnd.planning == "PLANNING":
            reply = await self._call(ctx, "planning", await self._planning_context(record, rnd))
            record.planning_results.append({"iteration": rnd.iteration, **reply.model_dump(mode="json")})
            if isinstance(reply, m.ProposeResult):
                experiment = ExperimentRecord(
                    iteration=rnd.iteration,
                    spec=reply.proposal.model_dump(mode="json"),
                    justification=reply.justification.model_dump(mode="json"),
                )
                record.experiments[experiment.id] = experiment
                rnd.experiment_id, rnd.planning = experiment.id, "POLICY_CHECK"
                load = reply.proposal.load
                ctx.emit(
                    "planning.proposed",
                    f"experiment proposed: {load.rate_rps} rps for {load.duration_seconds}s",
                    experiment_id=experiment.id,
                    rationale=reply.justification.rationale,
                )
            elif isinstance(reply, m.StopResult):
                rnd.planning, rnd.planner_stop_reason = "STOPPED", reply.reason
                ctx.emit("planning.stopped", f"planner stopped: {reply.reason}: {reply.justification.rationale}")
                return
            else:  # PlanningFailedResult: TIMEOUT, MODEL_ERROR, REVIEW_REJECTED, ...
                record.consecutive_replans += 1
                rnd.planning = "FAILED" if record.consecutive_replans > self.settings.max_replans else "PLANNING"
                ctx.emit("planning.failed", f"planning failed ({reply.reason}): {reply.message}", level="warning")
                return

        if rnd.planning == "DEFERRED" and rnd.defer_until and self.clock() < rnd.defer_until:
            return
        if rnd.planning in ("POLICY_CHECK", "DEFERRED"):
            experiment = record.experiments[rnd.experiment_id]
            request = m.PolicyRequest(
                experiment_id=experiment.id,
                attempt=rnd.attempt,
                experiment_spec=experiment.spec,
                campaign_spec=record.spec,
                campaign_state=state_view(record),
            )
            reply = await self._call(ctx, "policy_decision", request)
            experiment.policy_decisions.append({"attempt": rnd.attempt, **reply.model_dump()})
            status = (reply.status or "").upper()
            if status == "APPROVED" and reply.authorized_plan:
                rnd.authorized_plan = reply.authorized_plan
                rnd.run_id = reply.authorized_plan.get("run_id") or new_id()
                rnd.planning, experiment.status = "AUTHORIZED", "AUTHORIZED"
                record.consecutive_replans = 0
                ctx.emit("policy.approved", "experiment authorized", experiment_id=experiment.id, run_id=rnd.run_id)
            elif status == "DEFERRED":
                wait = reply.retry_after_seconds or self.settings.default_retry_after_seconds
                rnd.planning, rnd.defer_until = "DEFERRED", self.clock() + timedelta(seconds=wait)
                ctx.emit("policy.deferred", f"capacity busy; retry in {wait:g}s", level="warning")
            else:
                experiment.status = "FAILED"
                rnd.last_rejection = reply.model_dump()
                record.consecutive_replans += 1
                rnd.experiment_id = None
                rnd.planning = "FAILED" if record.consecutive_replans > self.settings.max_replans else "PLANNING"
                ctx.emit(
                    "policy.rejected", reply.reason or "proposal rejected", level="warning", violations=reply.violations
                )

    async def _planning_context(self, record: CampaignRecord, rnd: RoundState) -> m.PlanningContext:
        """Lareina's PlanningContext. Whole experiments and seconds (her contract is strict about ints); the history
        of earlier experiments is read from the evidence store, not from this record."""
        try:
            history = await self.documents.history(record.id, limit=self.settings.history_limit)
        except Exception as exc:  # storage outage: back off and retry the step instead of failing the campaign
            raise ServiceCallError("history", f"evidence store unavailable: {exc}", retryable=True) from exc
        budget, limits = record.remaining_budget, record.spec_value("constraints.budget", {}) or {}

        def left(key: str, limit: str) -> float:
            value = budget.get(key, limits.get(limit))
            return max(0.0, float(value or 0))

        return m.PlanningContext(
            campaign_id=record.id,
            campaign_spec=m.CampaignSpec.model_validate(record.spec),
            iteration=rnd.iteration,
            remaining_budget=m.RemainingBudget(
                experiments=int(left("experiments", "max_experiments")),
                runtime_seconds=int(left("runtime_seconds", "max_total_runtime_sec")),
                cost_usd=round(left("cost_usd", "max_cost_usd"), 6),
            ),
            history=history,
        )

    def _provisioning_context(self, record: CampaignRecord, rnd: RoundState) -> m.ProvisioningContext:
        return m.ProvisioningContext(
            campaign_id=record.id,
            deployment_id=rnd.deployment_id,
            backend=self.settings.provisioning_backend,
            namespace=self.settings.target_namespace,
            campaign=m.CampaignSpec.model_validate(record.spec),
            service=m.ServiceResources(
                cpu=float(rnd.service.get("cpu", self.settings.service_cpu)),
                memory_mb=int(rnd.service.get("memory_mb", self.settings.service_memory_mb)),
            ),
        )

    async def _branch_b(self, ctx: StepContext, rnd: RoundState) -> None:
        """Branch B (Akul): Provisioning Agent -> worker.authorize (manifest validation) -> worker.deploy.

        Uses the campaign's current service configuration, independent of this round's plan.
        """
        record = ctx.record
        if rnd.provisioning in ("READY", "FAILED", "CANCELLED"):
            return
        try:
            context = self._provisioning_context(record, rnd)
            if record.spec_value("target.type") == "endpoint":
                # Nothing to deploy: the harness registers the allowlisted, healthy endpoint as this round's deployment.
                rnd.deployment_created = True  # a registration may exist after a lost response; cleanup forgets it
                result = await self._call(ctx, "register_endpoint", context)
                return await self._deployment_update(ctx, rnd, result)
            if rnd.provisioning == "GENERATING":
                reply: m.ProvisioningResult = await self._call(ctx, "provisioning", context)
                if reply.status != m.ProvisioningStatus.PROPOSE:
                    return await self._provisioning_failed(ctx, rnd, reply.reason or "no proposal")
                rnd.provisioning_proposal = reply.model_dump(mode="json")
                rnd.provisioning = "VALIDATING"
                ctx.emit("provisioning.proposed", "Deployment manifests generated", deployment_id=rnd.deployment_id)
            if rnd.provisioning == "VALIDATING":
                request = m.AuthorizeProvisioningRequest(
                    context=context.model_dump(mode="json"), proposal=rnd.provisioning_proposal
                )
                try:
                    authorized: m.AuthorizedProvisioning = await self._call(ctx, "authorize_provisioning", request)
                except ServiceCallError as exc:
                    if exc.retryable:
                        raise
                    return await self._provisioning_failed(ctx, rnd, f"manifests rejected: {exc.detail or exc}")
                rnd.authorized_provisioning = authorized.model_dump(mode="json")
                ctx.emit("manifests.approved", "Deployment manifests authorized", deployment_id=rnd.deployment_id)
                # Return so the runner durably saves the exact bundle and identity before deployment.
                # This flag means "may exist", including a lost response or a stop during the call.
                rnd.deployment_created = True
                rnd.provisioning = "DEPLOYING"
                return
            if rnd.provisioning == "DEPLOYING":
                params = {"campaign_id": record.id, "deployment_id": rnd.deployment_id}
                try:
                    result = await self._call(ctx, "get_deployment", path_params=params)
                except ServiceCallError as exc:
                    if exc.status != 404:
                        raise
                    result = None
                if result is None or result.status == m.DeploymentStatus.DEPLOYING:
                    # Reconcile the saved bundle after a lost response or worker restart.
                    # The worker serializes identical retries using its deployment lock.
                    result = await self._call(ctx, "deploy", m.AuthorizedProvisioning.model_validate(
                        rnd.authorized_provisioning
                    ))
                return await self._deployment_update(ctx, rnd, result)
        except ServiceCallError as exc:
            if exc.retryable:
                raise
            await self._provisioning_failed(ctx, rnd, str(exc))

    async def _deployment_update(self, ctx: StepContext, rnd: RoundState, result: m.ProvisioningWorkerResult) -> None:
        rnd.deployment = result.model_dump(mode="json")
        if result.status == m.DeploymentStatus.READY:
            rnd.service_endpoint, rnd.host_endpoint = result.service_endpoint, result.host_endpoint
            rnd.provisioning = "READY"
            ctx.record.deployments.append({"iteration": rnd.iteration, **rnd.deployment})
            ctx.emit("deployment.ready", "service ready", endpoint=result.service_endpoint, host=result.host_endpoint)
        elif result.status == m.DeploymentStatus.DEPLOYING:
            rnd.provisioning = "DEPLOYING"
        else:
            await self._provisioning_failed(ctx, rnd, result.reason or f"deployment {result.status.value}")

    async def _provisioning_failed(self, ctx: StepContext, rnd: RoundState, reason: str) -> None:
        ctx.emit("provisioning.failed", reason, level="warning", attempt=rnd.provision_attempt)
        await self._cleanup_deployment(ctx, rnd)
        rnd.provision_attempt += 1
        if rnd.provision_attempt > self.settings.max_provision_attempts:
            rnd.provisioning = "FAILED"
            return
        rnd.deployment_id = new_id()  # the worker rejects reusing a deployment id with a different bundle
        rnd.provisioning_proposal = rnd.authorized_provisioning = rnd.deployment = None
        rnd.deployment_created = rnd.deployment_cleaned = False
        rnd.provisioning = "GENERATING"

    async def _executing(self, ctx: StepContext) -> StepResult:
        record, rnd = ctx.record, ctx.record.round
        experiment = self._experiment(record)
        if not rnd.run_submitted:
            # Lareina's ExecutionInput: execution data only. The Policy Validator's authorization stays with the
            # coordinator, which runs exactly the experiment spec the policy approved.
            approved = (rnd.authorized_plan or {}).get("experiment_spec") or experiment.spec
            request = m.ExecutionInput(
                campaign_id=record.id,
                experiment_id=experiment.id,
                run_id=rnd.run_id,
                campaign_spec=m.CampaignSpec.model_validate(record.spec),
                experiment_spec=m.ExperimentSpec.model_validate(approved),
                deployment=m.ProvisioningWorkerResult.model_validate(rnd.deployment),
            )
            await self._call(ctx, "submit_run", request)
            rnd.run_submitted, experiment.status = True, "RUNNING"
            experiment.run_ids.append(rnd.run_id)
            ctx.emit("run.submitted", "k6 run submitted", run_id=rnd.run_id)
            return StepResult(Phase.EXECUTING, self.settings.run_poll_seconds)
        execution: m.ExecutionRecord = await self._call(ctx, "get_run", path_params={"run_id": rnd.run_id})
        if execution.status in m.TERMINAL_STATUSES:
            rnd.run_result = _run_summary(execution)
            ctx.emit("run.finished", f"run {execution.status.value}", run_id=rnd.run_id, status=execution.status.value)
            return StepResult(Phase.CLEANING_UP)
        return StepResult(Phase.EXECUTING, self.settings.run_poll_seconds)

    async def _cleaning_up(self, ctx: StepContext) -> StepResult:
        """Remove the round's deployment (after every experiment and every failure), then route on the result."""
        record, rnd = ctx.record, ctx.record.round
        if rnd is not None:
            await self._cleanup_deployment(ctx, rnd)
        if record.stop_requested_at or record.stop_reason:
            record.stop_reason = record.stop_reason or StopReason.CANCELLED
            return StepResult(Phase.REPORTING)
        if rnd is None or rnd.run_result is None:
            return StepResult(Phase.EVALUATING)

        experiment = self._experiment(record)
        experiment.runs.append(rnd.run_result)
        self._charge_budget(record, rnd, experiment)
        status = (rnd.run_result.get("status") or "").upper()
        if status == "SUCCEEDED":
            return StepResult(Phase.PROCESSING)
        retryable = rnd.run_result.get("retryable") or status == "TIMED_OUT"
        if retryable and rnd.attempt < self.settings.max_run_attempts:
            return self._retry_round(ctx, f"run {status}; retrying")
        experiment.status = "FAILED"
        record.consecutive_failed_experiments += 1
        ctx.emit("experiment.failed", f"run {status}", level="error", experiment_id=experiment.id)
        return StepResult(Phase.EVALUATING)

    def _charge_budget(self, record: CampaignRecord, rnd: RoundState, experiment: ExperimentRecord) -> None:
        """Experiments, runtime and cost (per second of experiment time, COST_PER_SECOND_USD from the contracts)."""
        budget = record.remaining_budget
        seconds = dig(experiment.spec, "load.duration_seconds", 0) + dig(experiment.spec, "load.warmup_seconds", 0)
        if rnd.attempt == 1 and "experiments" in budget:
            budget["experiments"] -= 1
        if "runtime_seconds" in budget:
            budget["runtime_seconds"] -= seconds
        if "cost_usd" in budget:
            budget["cost_usd"] = round(budget["cost_usd"] - seconds * COST_PER_SECOND_USD, 6)
        # Service changes between rounds (CPU/memory) are not in the ExperimentSpec contract yet; every round deploys
        # record.current_service as approved.

    async def _processing(self, ctx: StepContext) -> StepResult:
        record, rnd = ctx.record, ctx.record.round
        experiment = self._experiment(record)
        request = m.EvidenceRequest(
            campaign_id=record.id,
            experiment_id=experiment.id,
            run_id=rnd.run_id,
            execution_result=rnd.run_result,
            experiment_spec=experiment.spec,
            campaign_spec=record.spec,
        )
        reply = await self._call(ctx, "process_evidence", request)
        evidence = reply.model_dump()
        evidence.setdefault("service", rnd.service)
        experiment.evidence = evidence
        quality = (reply.quality or {}).get("status", "INVALID").upper()
        ctx.emit("evidence.recorded", f"evidence quality {quality}", experiment_id=experiment.id, quality=quality)
        if quality in ("VALID", "PARTIAL"):
            experiment.status = "FINISHED"
            record.consecutive_failed_experiments = 0
            return StepResult(Phase.ANALYZING)
        if (reply.quality or {}).get("retryable") and rnd.attempt < self.settings.max_run_attempts:
            return self._retry_round(ctx, "invalid measurement; retrying")
        experiment.status = "FAILED"
        record.consecutive_failed_experiments += 1
        return StepResult(Phase.EVALUATING)

    async def _analyzing(self, ctx: StepContext) -> StepResult:
        record = ctx.record
        experiment = self._experiment(record)
        flow = (experiment.evidence or {}).get("flow")
        if flow is not None:
            # The flow evidence already names the failing step and its responses; it is stated as-is rather than
            # sent to the analysis model, which never receives the flow's inputs.
            experiment.feedback = {"findings": [flow.get("summary") or ""], "hypotheses": []}
            ctx.emit("analysis.skipped", f"user flow {flow.get('verdict')}: {flow.get('summary')}",
                     experiment_id=experiment.id)
            return StepResult(Phase.EVALUATING)
        request = m.AnalysisRequest(
            campaign_id=record.id, campaign_spec=record.spec, latest_evidence=experiment.evidence
        )
        reply = await self._call(ctx, "analysis", request)
        unknown = [i for i in reply.referenced_experiment_ids if i not in record.experiments]
        if unknown:
            ctx.emit("analysis.unknown_references", "analysis cited unknown experiments", level="warning", ids=unknown)
        analysis = reply.model_dump(exclude={"usage"})
        analysis["referenced_experiment_ids"] = [i for i in reply.referenced_experiment_ids if i in record.experiments]
        experiment.feedback, experiment.analysis = reply.feedback.model_dump(), analysis
        if reply.status == "FAILED":
            # Interpretation failure must not erase evidence or masquerade as
            # successful model feedback. Deterministic stop evaluation can proceed.
            ctx.emit(
                "analysis.failed", f"analysis unavailable: {reply.reason}", level="warning", experiment_id=experiment.id
            )
        elif reply.status == "SKIPPED":
            ctx.emit("analysis.skipped", f"analysis skipped: {reply.reason}", experiment_id=experiment.id)
        else:
            ctx.emit("analysis.completed", "feedback recorded", experiment_id=experiment.id)
        return StepResult(Phase.EVALUATING)

    async def _evaluating(self, ctx: StepContext) -> StepResult:
        record = ctx.record
        decision = evaluate_stop(record, self.settings)
        record.stop_decisions.append(decision)
        self._archive_round(record)
        if decision["decision"] == "CONTINUE":
            ctx.emit("stop.continue", decision["explanation"])
            return StepResult(Phase.PREPARING)
        record.stop_reason = StopReason(decision["reason"])
        ctx.emit("stop.stop", decision["explanation"], reason=decision["reason"])
        return StepResult(Phase.REPORTING)

    async def _reporting(self, ctx: StepContext) -> StepResult:
        record = ctx.record
        if record.round is not None:
            await self._cleanup_deployment(ctx, record.round)
            self._archive_round(record)
        record.stop_reason = record.stop_reason or StopReason.FAILURE
        record.status = FINAL_STATUS[record.stop_reason]
        record.finished_at = self.clock()
        record.report = build_report(record)
        ctx.emit("report.generated", "final report generated")
        ctx.emit(
            f"campaign.{record.status.value.lower()}",
            f"campaign {record.status.value}",
            stop_reason=record.stop_reason.value,
        )
        return StepResult(Phase.DONE)

    async def _stop_now(self, ctx: StepContext) -> StepResult:
        """User stop or kill switch: cancel the run, remove the deployment, then report (partial) as CANCELLED."""
        record, rnd = ctx.record, ctx.record.round
        if rnd is not None:
            if rnd.run_submitted and rnd.run_result is None:
                receipt: m.CancellationReceipt = await self._call(
                    ctx,
                    "cancel_run",
                    m.CancelRequest(reason=record.stop_request_reason or "stop"),
                    path_params={"run_id": rnd.run_id},
                )
                rnd.run_result = {
                    "run_id": receipt.run_id,
                    "status": receipt.status.value,
                    "reason": record.stop_request_reason or "stop",
                    "requested_at": receipt.requested_at.isoformat(),
                }
                ctx.emit("run.cancelled", "run cancelled", run_id=rnd.run_id)
            experiment = self._experiment(record)
            if experiment and experiment.status not in ("FINISHED", "FAILED"):
                experiment.status = "CANCELLED"
            await self._cleanup_deployment(ctx, rnd)
        record.stop_reason = StopReason.CANCELLED
        ctx.emit("stop.requested", record.stop_request_reason or "stop requested", level="warning")
        return StepResult(Phase.REPORTING)


def flow_experiment(spec: dict[str, Any]) -> dict[str, Any]:
    """The single ExperimentSpec of a flow_verification campaign: run.users users, each running the journey
    run.journeys_per_user times within run.max_duration_sec (k6 per-vu-iterations)."""
    run = dig(spec, "flow.run", {}) or {}
    users, journeys = int(run.get("users", 1)), int(run.get("journeys_per_user", 3))
    load = {
        "executor": "per-vu-iterations", "rate_rps": users, "duration_seconds": int(run.get("max_duration_sec", 300)),
        "warmup_seconds": 0, "pre_allocated_vus": users, "max_vus": users, "iterations": journeys,
    }
    threshold = float(run.get("pass_threshold", 1.0))
    return {"load": load, "hypothesis": f"at least {threshold:.0%} of {users * journeys} journeys complete"}


def _run_summary(execution: m.ExecutionRecord) -> dict[str, Any]:
    """What the coordinator keeps of an ExecutionRecord: everything except the echoed request."""
    return {
        "run_id": execution.request.run_id,
        **execution.model_dump(mode="json", exclude={"request"}),
        "status": execution.status.value,
    }


def _title(spec: dict[str, Any]) -> str:
    objective = (dig(spec, "objective.type") or "campaign").replace("_", " ").capitalize()
    target = dig(spec, "target.image") or dig(spec, "target.git.url") or dig(spec, "target.url") or "target"
    return f"{objective} of {target}"


def _draft_from(record: CampaignRecord, version: SpecVersion) -> m.RequestDraft:
    """RequestDraft rebuilt from resolved specs, so a BLOCKED request can be fixed in the next round.

    Defaults are never stored in a draft (request LLD), so only values the user gave are kept.
    """
    user_paths = {path for path, source in version.field_sources.items() if source == "user"}

    def keep(data: dict[str, Any], prefix: str) -> dict[str, Any]:
        kept: dict[str, Any] = {}
        for key, value in data.items():
            path = f"{prefix}{key}"
            if isinstance(value, dict):
                nested = keep(value, path + ".")
                if nested:
                    kept[key] = nested
            elif path in user_paths:
                kept[key] = value
        return kept

    target = keep(dict(version.specs[0].get("target") or {}), "target.") if version.specs else {}
    specs = [
        keep({k: v for k, v in spec.items() if k != "target"}, f"specs[{i}].") for i, spec in enumerate(version.specs)
    ]
    return m.RequestDraft(
        session_id=record.session_id,
        target=target,
        specs=specs,
        total_budget_usd=version.total_budget_usd if "total_budget_usd" in user_paths else None,
        field_sources={p: s for p, s in version.field_sources.items() if s == "user"},
        round=record.understanding_round,
        shared_settings=(record.draft or {}).get("shared_settings", {}),
        form_values=(record.draft or {}).get("form_values", {}),
    )
