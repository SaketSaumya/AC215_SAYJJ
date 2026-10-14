"""Request Validator: deterministic checks on a CampaignSpec before a campaign starts.

User can fix it -> BLOCKED; not allowed -> REJECTED. All failed checks are reported.
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from pydantic import ValidationError

from atlas_contracts.campaign import CampaignSpec, ObjectiveType, TargetType
from atlas_contracts.request import (
    CampaignValidationResult,
    IssueCode,
    ValidationIssue,
    ValidationStatus,
)


# ---------- configuration ----------

@dataclass(frozen=True)
class PlatformLimits:
    """Platform caps. TODO: replace with the shared PlatformPolicy once agreed."""
    max_rps: int = 10_000
    max_concurrency: int = 1_000
    max_experiment_duration_sec: int = 1_800
    max_total_runtime_sec: int = 6 * 3_600
    max_experiments: int = 50
    # endpoint targets are only allowed for our own sample service
    sample_endpoints: tuple[str, ...] = field(default_factory=lambda: ("http://quickpizza:3333",))


class ImageOwnership(Protocol):
    def owns(self, user_id: str, image: str) -> bool: ...


class AllowAllOwnership:
    """TODO: replace with a read-only DB lookup of the images each user uploaded."""
    def owns(self, user_id: str, image: str) -> bool:
        return True


# A probe returns None when healthy, or a short error message.
ReachabilityProbe = Callable[[CampaignSpec], str | None]


def no_probe(spec: CampaignSpec) -> str | None:
    """TODO: real health check (GET health_path, never the workload request)."""
    return None


# Rough cost model for the budget feasibility check. TODO: agree with the team.
COST_PER_EXPERIMENT_USD = 0.05


# ---------- validator ----------

class RequestValidator:
    def __init__(
        self,
        limits: PlatformLimits = PlatformLimits(),
        ownership: ImageOwnership = AllowAllOwnership(),
        probe: ReachabilityProbe = no_probe,
    ) -> None:
        self.limits = limits
        self.ownership = ownership
        self.probe = probe

    def validate(self, request_id: str, user_id: str, spec: CampaignSpec | dict[str, Any]) -> CampaignValidationResult:
        # Stop early if the spec doesn't parse.
        if isinstance(spec, dict):
            try:
                spec = CampaignSpec.model_validate(spec)
            except ValidationError as e:
                issues = [
                    ValidationIssue(
                        field=".".join(str(p) for p in err["loc"]) or None,
                        code=IssueCode.SCHEMA_INVALID,
                        message=err["msg"],
                    )
                    for err in e.errors()
                ]
                return self._result(request_id, None, issues)

        issues: list[ValidationIssue] = []
        issues += self._check_target_fields(spec)
        issues += self._check_scope(spec)
        issues += self._check_constraints(spec)
        issues += self._check_budget(spec)

        # Authorization runs before any network access.
        auth_issues = self._check_authorization(user_id, spec)
        issues += auth_issues

        # Only probe the network when every other check passed.
        if not issues:
            issues += self._check_reachability(spec)

        return self._result(request_id, spec, issues)

    # ----- checks -----

    def _check_target_fields(self, spec: CampaignSpec) -> list[ValidationIssue]:
        t = spec.target
        if t.type is TargetType.ENDPOINT and not t.url:
            return [_issue("target.url", IssueCode.MISSING_FIELD, "endpoint targets need a url")]
        if t.type is TargetType.DOCKER_IMAGE:
            out = []
            if not t.image:
                out.append(_issue("target.image", IssueCode.MISSING_FIELD, "docker_image targets need an image"))
            if t.port is None:
                out.append(_issue("target.port", IssueCode.MISSING_FIELD, "which port does the service listen on?"))
            return out
        return []

    def _check_scope(self, spec: CampaignSpec) -> list[ValidationIssue]:
        out = []
        if spec.target.type is TargetType.GIT_REPO:
            out.append(_issue("target.type", IssueCode.TARGET_UNSUPPORTED, "git_repo targets are not supported yet"))
        obj = spec.objective.type
        if obj is ObjectiveType.CAPACITY_ESTIMATION and spec.slo.is_empty():
            out.append(_issue("slo", IssueCode.SLO_REQUIRED, "capacity_estimation needs at least one SLO"))
        if obj is ObjectiveType.PERFORMANCE_CHARACTERIZATION and spec.workload.target_rps is None:
            out.append(_issue("workload.target_rps", IssueCode.MISSING_FIELD,
                              "performance_characterization needs a target_rps"))
        return out

    def _check_constraints(self, spec: CampaignSpec) -> list[ValidationIssue]:
        out = []
        b, e, lim = spec.constraints.budget, spec.constraints.execution, self.limits

        if e.max_experiment_duration_sec > b.max_total_runtime_sec:
            out.append(_issue("constraints.execution.max_experiment_duration_sec",
                              IssueCode.CONFLICTING_CONSTRAINTS,
                              "one experiment cannot be longer than the whole campaign"))
        rps = spec.workload.target_rps
        if rps is not None and rps > e.max_rps:
            out.append(_issue("workload.target_rps", IssueCode.CONFLICTING_CONSTRAINTS,
                              f"target_rps {rps} is above your max_rps {e.max_rps}"))

        caps = [
            ("constraints.execution.max_rps", e.max_rps, lim.max_rps),
            ("constraints.execution.max_concurrency", e.max_concurrency, lim.max_concurrency),
            ("constraints.execution.max_experiment_duration_sec", e.max_experiment_duration_sec,
             lim.max_experiment_duration_sec),
            ("constraints.budget.max_total_runtime_sec", b.max_total_runtime_sec, lim.max_total_runtime_sec),
            ("constraints.budget.max_experiments", b.max_experiments, lim.max_experiments),
        ]
        for path, value, cap in caps:
            if value > cap:
                out.append(_issue(path, IssueCode.LIMIT_EXCEEDS_PLATFORM,
                                  f"{value} is above the platform limit of {cap}"))
        return out

    def _check_budget(self, spec: CampaignSpec) -> list[ValidationIssue]:
        b = spec.constraints.budget
        estimate = b.max_experiments * COST_PER_EXPERIMENT_USD
        if estimate > b.max_cost_usd:
            return [_issue("constraints.budget.max_cost_usd", IssueCode.BUDGET_INFEASIBLE,
                           f"{b.max_experiments} experiments may cost about ${estimate:.2f}, "
                           f"above your budget of ${b.max_cost_usd:.2f}")]
        return []

    def _check_authorization(self, user_id: str, spec: CampaignSpec) -> list[ValidationIssue]:
        t = spec.target
        if t.type is TargetType.DOCKER_IMAGE and t.image and not self.ownership.owns(user_id, t.image):
            return [_issue("target.image", IssueCode.NOT_AUTHORIZED, "this image was not uploaded by you")]
        if t.type is TargetType.ENDPOINT and t.url and _normalize(t.url) not in {
            _normalize(u) for u in self.limits.sample_endpoints
        }:
            return [_issue("target.url", IssueCode.NOT_AUTHORIZED,
                           "only the sample service can be tested as an endpoint for now")]
        return []

    def _check_reachability(self, spec: CampaignSpec) -> list[ValidationIssue]:
        error = self.probe(spec)
        if error is None:
            return []
        code = IssueCode.IMAGE_NOT_FOUND if spec.target.type is TargetType.DOCKER_IMAGE else IssueCode.UNREACHABLE
        return [_issue("target", code, error)]

    # ----- helpers -----

    @staticmethod
    def _result(request_id: str, spec: CampaignSpec | None, issues: list[ValidationIssue]) -> CampaignValidationResult:
        status = CampaignValidationResult.status_for(issues)
        return CampaignValidationResult(
            request_id=request_id,
            status=status,
            spec=spec if status is ValidationStatus.ACCEPTED else None,
            issues=issues,
        )


def _issue(field_path: str | None, code: IssueCode, message: str) -> ValidationIssue:
    return ValidationIssue(field=field_path, code=code, message=message)


def _normalize(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()