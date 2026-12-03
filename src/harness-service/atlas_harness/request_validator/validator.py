"""Request Validator: deterministic checks on the CampaignSpecs of one request before they start.

User can fix it -> BLOCKED; not allowed -> REJECTED. All failed checks are reported.
"""

import os
import stat
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from pydantic import ValidationError

from atlas_contracts.campaign import CampaignSpec, GitSource, ObjectiveType, Target, TargetType, Upload, UploadKind
from atlas_contracts.endpoints import allowed_origins, endpoint_origin, same_origin_url
from atlas_contracts.flow import flow_problems
from atlas_contracts.git_hosts import git_host_allowed, git_hosts_from_env
from atlas_contracts.request import (
    COST_PER_SECOND_USD,
    CampaignValidationResult,
    IssueCode,
    ValidationIssue,
    ValidationStatus,
)

from atlas_harness.endpoint_allowlist import DEFAULT_ENDPOINT, configured_endpoints_from_env


# ---------- configuration ----------

@dataclass(frozen=True)
class PlatformLimits:
    """Platform caps. TODO: replace with the shared PlatformPolicy once agreed."""
    max_campaigns: int = 5
    max_rps: int = 10_000
    max_concurrency: int = 1_000
    max_experiment_duration_sec: int = 1_800
    max_total_runtime_sec: int = 6 * 3_600
    max_experiments: int = 50
    max_upload_bytes: int = 2 * 1024**3  # uploaded image tar or Dockerfile zip, also its unzipped size
    # Uploads must sit under ATLAS_UPLOAD_ROOT when it is set; not set = not checked (local runs).
    # The public coordinator resolves upload IDs within each authenticated user's directory.
    upload_root: str | None = field(default_factory=lambda: os.environ.get("ATLAS_UPLOAD_ROOT") or None)
    # Running endpoints ATLAS may load when the validator is not given the live allowlist (EndpointAllowlist)
    sample_endpoints: tuple[str, ...] = field(default_factory=lambda: allowed_endpoints_from_env())
    # Git hosts Provisioning may clone from (ATLAS_ALLOWED_GIT_HOSTS)
    git_hosts: tuple[str, ...] = field(default_factory=git_hosts_from_env)


DEFAULT_SAMPLE_ENDPOINT = DEFAULT_ENDPOINT


def allowed_endpoints_from_env() -> tuple[str, ...]:
    """The configured part of the allowlist (ATLAS_ALLOWED_ENDPOINTS); see atlas_harness.endpoint_allowlist."""
    return configured_endpoints_from_env()


class ImageOwnership(Protocol):
    def owns(self, user_id: str, image: str) -> bool: ...


class AllowAllOwnership:
    """TODO: replace with a read-only DB lookup of the images each user uploaded."""

    def owns(self, user_id: str, image: str) -> bool:
        return True


# A probe returns None when healthy, or a short error message.
ReachabilityProbe = Callable[[CampaignSpec], str | None]


def no_probe(spec: CampaignSpec) -> str | None:
    """Always healthy, never touches the network. The default, so tests stay offline."""
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could send the check to a host that is not on the allowlist, so it is never followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIRECTS = urllib.request.build_opener(_NoRedirect)


class HttpProbe:
    """Health check of an endpoint target: GET url + health_path (or "/"), healthy on 2xx/3xx (not followed).
    Never sends the workload request. First version: a synchronous standard-library call."""

    def __init__(self, timeout_sec: float = 3.0) -> None:
        self.timeout_sec = timeout_sec

    def __call__(self, spec: CampaignSpec) -> str | None:
        path = spec.target.health_path or "/"
        try:
            url = same_origin_url(spec.target.url, path if path.startswith("/") else "/" + path)
        except ValueError as exc:
            return f"health check refused: {exc}"
        try:
            with _NO_REDIRECTS.open(url, timeout=self.timeout_sec) as response:
                status = response.status
        except urllib.error.HTTPError as e:  # also a 3xx: redirects are not followed, a redirect is healthy
            return None if e.code < 400 else f"health check {url} returned HTTP {e.code}"
        except (urllib.error.URLError, OSError) as e:  # refused, unknown host, timeout
            return f"health check {url} failed: {getattr(e, 'reason', e)}"
        return None if status < 400 else f"health check {url} returned HTTP {status}"


# ---------- validator ----------

class RequestValidator:
    def __init__(
        self,
        limits: PlatformLimits | None = None,
        ownership: ImageOwnership | None = None,
        probe: ReachabilityProbe = no_probe,
        allowed_endpoints: Callable[[], tuple[str, ...]] | None = None,
    ) -> None:
        self.limits = limits or PlatformLimits()  # built here, so ATLAS_ALLOWED_ENDPOINTS is read at use
        self.ownership = ownership or AllowAllOwnership()
        self.probe = probe  # HttpProbe() for real health checks
        # The live allowlist (EndpointAllowlist.origins), read on every request; limits.sample_endpoints otherwise
        self.allowed_endpoints = allowed_endpoints or (lambda: self.limits.sample_endpoints)

    def validate(
        self,
        request_id: str,
        user_id: str,
        specs: list[CampaignSpec | dict[str, Any]],
        total_budget_usd: float,
    ) -> CampaignValidationResult:
        # Stop early if any spec doesn't parse.
        parsed: list[CampaignSpec] = []
        issues: list[ValidationIssue] = []
        for i, spec in enumerate(specs):
            if isinstance(spec, dict):
                try:
                    spec = CampaignSpec.model_validate(spec)
                except ValidationError as e:
                    issues += [
                        _issue(_spec_path(i, ".".join(str(p)
                               for p in err["loc"])), IssueCode.SCHEMA_INVALID, err["msg"])
                        for err in e.errors()
                    ]
                    continue
            parsed.append(spec)
        if issues:
            return self._result(request_id, [], issues)

        issues += self._check_campaigns(parsed, total_budget_usd)
        for i, spec in enumerate(parsed):
            issues += [_with_prefix(i, issue) for issue in self._check_spec(spec)]

        if parsed:
            mismatch = any(issue.code is IssueCode.TARGET_MISMATCH for issue in issues)
            issues += self._check_targets(user_id, parsed, mismatch)

        # Only probe the network when every other check passed, and only endpoints: a Docker image
        # is not running before provisioning, and the Provisioning Worker checks its readiness.
        if not issues and parsed[0].target.type is TargetType.ENDPOINT:
            issues += self._check_reachability(parsed[0])

        return self._result(request_id, parsed, issues)

    # ----- checks across campaigns -----

    def _check_campaigns(self, specs: list[CampaignSpec], total_budget_usd: float) -> list[ValidationIssue]:
        if not specs:
            return [_issue("specs", IssueCode.MISSING_FIELD, "at least one campaign is required")]
        out = []
        if len(specs) > self.limits.max_campaigns:
            out.append(_issue("specs", IssueCode.LIMIT_EXCEEDS_PLATFORM,
                              f"{len(specs)} campaigns is above the platform limit of {self.limits.max_campaigns}"))
        for i, spec in enumerate(specs[1:], start=1):
            if spec.target != specs[0].target:
                out.append(_issue(f"specs[{i}].target", IssueCode.TARGET_MISMATCH,
                                  "all campaigns in one request must test the same target"))
        total = sum(s.constraints.budget.max_cost_usd for s in specs)
        if _exceeds(total, total_budget_usd):
            out.append(_issue("total_budget_usd", IssueCode.BUDGET_INFEASIBLE,
                              f"campaign budgets add up to ${total:.2f}, "
                              f"above the total budget of ${total_budget_usd:.2f}"))
        return out

    # ----- checks on one campaign (paths relative to the spec) -----

    def _check_spec(self, spec: CampaignSpec) -> list[ValidationIssue]:
        return self._check_objective(spec) + self._check_constraints(spec) + self._check_budget(spec)

    def _check_objective(self, spec: CampaignSpec) -> list[ValidationIssue]:
        out = []
        obj = spec.objective.type
        if obj is ObjectiveType.CAPACITY_ESTIMATION and spec.slo.is_empty():
            out.append(_issue("slo", IssueCode.SLO_REQUIRED, "capacity_estimation needs at least one SLO"))
        if obj is ObjectiveType.PERFORMANCE_CHARACTERIZATION and spec.workload.target_rps is None:
            out.append(_issue("workload.target_rps", IssueCode.MISSING_FIELD,
                              "performance_characterization needs a target_rps"))
        if obj is ObjectiveType.FLOW_VERIFICATION:
            out += self._check_flow(spec)
        elif spec.flow is not None:
            out.append(_issue("flow", IssueCode.CONFLICTING_CONSTRAINTS,
                              "a user flow needs the flow_verification objective"))
        return out

    def _check_flow(self, spec: CampaignSpec) -> list[ValidationIssue]:
        """The journey's structure (variables saved before use, relative paths) and its run size against the
        campaign's and the platform's limits."""
        flow = spec.flow
        if flow is None:
            return [_issue("flow", IssueCode.MISSING_FIELD,
                           "flow_verification needs a user flow with at least one step")]
        out = [_issue(field, IssueCode.SCHEMA_INVALID, message) for field, message in flow_problems(flow)]
        run, e, lim = flow.run, spec.constraints.execution, self.limits
        if run.users > e.max_concurrency:
            out.append(_issue("flow.run.users", IssueCode.CONFLICTING_CONSTRAINTS,
                              f"{run.users} users is above your max_concurrency {e.max_concurrency}"))
        if run.users > lim.max_concurrency:
            out.append(_issue("flow.run.users", IssueCode.LIMIT_EXCEEDS_PLATFORM,
                              f"{run.users} users is above the platform limit of {lim.max_concurrency}"))
        if run.max_duration_sec > e.max_experiment_duration_sec:
            out.append(_issue("flow.run.max_duration_sec", IssueCode.CONFLICTING_CONSTRAINTS,
                              f"{run.max_duration_sec}s is above your max_experiment_duration_sec "
                              f"{e.max_experiment_duration_sec}"))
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

        if rps is not None and rps > lim.max_rps:
            out.append(_issue("workload.target_rps", IssueCode.LIMIT_EXCEEDS_PLATFORM,
                              f"target_rps {rps} is above the platform limit of {lim.max_rps} RPS"))
        # max_rps equal to an over-limit target_rps is the agent's default copying it: already reported above.
        max_rps_reported = rps is not None and rps > lim.max_rps and e.max_rps == rps

        caps = [
            ("constraints.execution.max_rps", e.max_rps, None if max_rps_reported else lim.max_rps),
            ("constraints.execution.max_concurrency", e.max_concurrency, lim.max_concurrency),
            ("constraints.execution.max_experiment_duration_sec", e.max_experiment_duration_sec,
             lim.max_experiment_duration_sec),
            ("constraints.budget.max_total_runtime_sec", b.max_total_runtime_sec, lim.max_total_runtime_sec),
            ("constraints.budget.max_experiments", b.max_experiments, lim.max_experiments),
        ]
        for path, value, cap in caps:
            if cap is not None and value > cap:
                out.append(_issue(path, IssueCode.LIMIT_EXCEEDS_PLATFORM,
                                  f"{value} is above the platform limit of {cap}"))
        return out

    def _check_budget(self, spec: CampaignSpec) -> list[ValidationIssue]:
        b = spec.constraints.budget
        if spec.objective.type is ObjectiveType.FLOW_VERIFICATION and spec.flow is not None:
            # A flow is one run of at most max_duration_sec, not a search over several experiments.
            duration = spec.flow.run.max_duration_sec
            estimate = duration * COST_PER_SECOND_USD
            if _exceeds(estimate, b.max_cost_usd):
                return [_issue("constraints.budget.max_cost_usd", IssueCode.BUDGET_INFEASIBLE,
                               f"a flow run of up to {duration}s may cost ${estimate:.2f}, "
                               f"above this campaign's budget of ${b.max_cost_usd:.2f}")]
            return []
        duration = spec.constraints.execution.max_experiment_duration_sec
        estimate = b.max_experiments * duration * COST_PER_SECOND_USD
        if _exceeds(estimate, b.max_cost_usd):
            return [_issue("constraints.budget.max_cost_usd", IssueCode.BUDGET_INFEASIBLE,
                           f"{b.max_experiments} experiments of up to {duration}s "
                           f"may cost ${estimate:.2f}, above this campaign's budget of ${b.max_cost_usd:.2f}")]
        return []

    # ----- checks on the target -----

    def _check_targets(self, user_id: str, specs: list[CampaignSpec], mismatch: bool) -> list[ValidationIssue]:
        # Shared target: checked once, paths "target...".
        if not mismatch:
            return self._check_target(specs[0]) + self._check_authorization(user_id, specs[0])
        # Targets differ: each distinct target once, paths "specs[i].target..." for its first campaign.
        out: list[ValidationIssue] = []
        seen: list[Target] = []  # a list, not a set: Target holds a dict, so it is not hashable
        for i, spec in enumerate(specs):
            if spec.target in seen:
                continue
            seen.append(spec.target)
            target_issues = self._check_target(spec) + self._check_authorization(user_id, spec)
            out += [_with_prefix(i, issue) for issue in target_issues]
        return out

    def _check_target(self, spec: CampaignSpec) -> list[ValidationIssue]:
        t = spec.target
        if t.type is TargetType.GIT_REPO:
            return [_issue("target.type", IssueCode.TARGET_UNSUPPORTED, "git_repo targets are not supported yet")]
        if t.type is TargetType.ENDPOINT and not t.url:
            return [_issue("target.url", IssueCode.MISSING_FIELD, "endpoint targets need a url")]
        if t.type is TargetType.ENDPOINT:
            try:
                endpoint_origin(t.url)
            except ValueError as exc:
                return [_issue("target.url", IssueCode.SCHEMA_INVALID, f"{exc}; put the path in the request")]
        out = []
        if t.type is TargetType.DOCKER_IMAGE:
            sources = sum(x is not None for x in (t.image, t.upload, t.git))
            if sources == 0:
                out.append(_issue("target.upload", IssueCode.MISSING_FIELD,
                                  "upload the service as an image tar, give an image, or give a Git repository"))
            elif sources > 1:
                out.append(_issue("target", IssueCode.CONFLICTING_CONSTRAINTS,
                                  "give one image source: an image, an upload or a Git repository"))
            if t.upload:
                out += self._check_upload(t.upload)
            if t.git:
                out += _check_git(t.git, self.limits.git_hosts)
            if t.port is None:
                out.append(_issue("target.port", IssueCode.MISSING_FIELD, "which port does the service listen on?"))
        return out

    def _check_upload(self, upload: Upload) -> list[ValidationIssue]:
        """Checks the uploaded file without running anything: present, within the size limit,
        and the expected format. Building or loading the image is Provisioning's job."""
        path = Path(upload.path)
        # Checked before the file is touched; resolve() also follows symlinks out of the folder.
        root = self.limits.upload_root
        if root and not path.resolve().is_relative_to(Path(root).resolve()):
            return [_issue("target.upload", IssueCode.NOT_AUTHORIZED,
                           "the upload is not in the platform's upload folder")]
        if not path.is_file():
            return [_upload_issue("the uploaded file was not found; please upload it again")]
        size = path.stat().st_size
        if size == 0:
            return [_upload_issue("the uploaded file is empty")]
        if size > self.limits.max_upload_bytes:
            return [_upload_issue(f"the uploaded file is {size / 1e6:.0f} MB, above the limit of "
                                  f"{self.limits.max_upload_bytes / 1e6:.0f} MB")]
        if upload.kind is UploadKind.IMAGE_TAR:
            return _check_image_tar(path, upload.sha256, self.limits.max_upload_bytes)
        return _check_dockerfile_zip(path, self.limits.max_upload_bytes)

    def _check_authorization(self, user_id: str, spec: CampaignSpec) -> list[ValidationIssue]:
        t = spec.target
        if t.type is TargetType.DOCKER_IMAGE and t.image and not self.ownership.owns(user_id, t.image):
            return [_issue("target.image", IssueCode.NOT_AUTHORIZED, "this image was not uploaded by you")]
        if t.type is TargetType.ENDPOINT and t.url and _normalize(t.url) not in allowed_origins(
            self.allowed_endpoints()
        ):
            return [_issue("target.url", IssueCode.NOT_AUTHORIZED,
                           "this endpoint is not on the platform's allowlist; ask an administrator to add it")]
        return []

    def _check_reachability(self, spec: CampaignSpec) -> list[ValidationIssue]:
        error = self.probe(spec)
        if error is None:
            return []
        return [_issue("target", IssueCode.UNREACHABLE, error)]

    # ----- helpers -----

    @staticmethod
    def _result(request_id: str, specs: list[CampaignSpec], issues: list[ValidationIssue]) -> CampaignValidationResult:
        status = CampaignValidationResult.status_for(issues)
        return CampaignValidationResult(
            request_id=request_id,
            status=status,
            specs=specs if status is ValidationStatus.ACCEPTED else [],
            issues=issues,
        )


def _issue(field_path: str | None, code: IssueCode, message: str) -> ValidationIssue:
    return ValidationIssue(field=field_path, code=code, message=message)


def _spec_path(i: int, path: str) -> str:
    return f"specs[{i}].{path}" if path else f"specs[{i}]"


def _with_prefix(i: int, issue: ValidationIssue) -> ValidationIssue:
    return issue.model_copy(update={"field": _spec_path(i, issue.field or "")})


def _exceeds(amount: float, budget: float) -> bool:
    # Float tolerance: three campaigns of $0.92/3 add up to 0.9200000000000002.
    return amount > budget + 1e-9


def _check_git(git: GitSource, hosts: tuple[str, ...]) -> list[ValidationIssue]:
    """The repository must be on an allowlisted Git host: provisioning clones it from inside the platform, so a
    host chosen by the user could reach the platform's own network. Names are matched exactly; a name that only
    looks public is not enough. Provisioning checks the list again before cloning, with redirects off. Cloning and
    building happen later; the URL and ref formats are already enforced by the GitSource contract."""
    if not git_host_allowed(git.url, hosts):
        return [_issue("target.git.url", IssueCode.NOT_AUTHORIZED,
                       "ATLAS builds repositories only from these Git hosts: " + ", ".join(hosts)
                       + " (an administrator can add others with ATLAS_ALLOWED_GIT_HOSTS)")]
    return []


def _upload_issue(message: str) -> ValidationIssue:
    return _issue("target.upload", IssueCode.UPLOAD_INVALID, message)


def _check_image_tar(path: Path, sha256: str | None = None, max_bytes: int = 2 * 1024**3) -> list[ValidationIssue]:
    from atlas_contracts.image_archive import inspect_image_archive
    try:
        inspect_image_archive(path, expected_sha256=sha256, max_bytes=max_bytes)
    except ValueError as exc:
        return [_upload_issue(str(exc))]
    return []


def _check_dockerfile_zip(path: Path, max_unzipped_bytes: int) -> list[ValidationIssue]:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()  # reads the zip's index only, nothing is unpacked
    except (zipfile.BadZipFile, OSError):
        return [_upload_issue("the uploaded file is not a readable zip file")]
    names = [e.filename.replace("\\", "/") for e in entries]
    out = []
    # Provisioning unpacks the zip to build it: no path may point outside that folder, and no
    # symlink either (later entries could be written through it).
    unsafe = [n for n, e in zip(names, entries)
              if n.startswith("/") or ".." in PurePosixPath(n).parts or n[1:2] == ":"
              or stat.S_ISLNK(e.external_attr >> 16)]
    if unsafe:
        out.append(_upload_issue(f"the zip contains an unsafe path: {unsafe[0]}"))
    unzipped = sum(e.file_size for e in entries)
    if unzipped > max_unzipped_bytes:
        out.append(_upload_issue(f"the zip unpacks to {unzipped / 1e6:.0f} MB, above the limit of "
                                 f"{max_unzipped_bytes / 1e6:.0f} MB"))
    # The Dockerfile sits at the top, or inside the one folder that zipping a folder creates
    # (ignoring the __MACOSX folder that macOS adds).
    tops = {n.split("/", 1)[0] for n in names} - {"__MACOSX"}
    allowed = {"Dockerfile"} | ({f"{top}/Dockerfile" for top in tops} if len(tops) == 1 else set())
    if not allowed & set(names):
        out.append(_upload_issue("the zip has no Dockerfile at the top level"))
    return out


def _normalize(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()
