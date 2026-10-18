"""Campaign phases, statuses and stop reasons (docs/design/coordinator.md §2)."""

from enum import StrEnum


class Phase(StrEnum):
    UNDERSTANDING = "UNDERSTANDING"
    NEEDS_INPUT = "NEEDS_INPUT"
    VALIDATING = "VALIDATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PREPARING = "PREPARING"  # branch A (planning + policy) and branch B (provisioning) in parallel
    EXECUTING = "EXECUTING"
    CLEANING_UP = "CLEANING_UP"
    PROCESSING = "PROCESSING"
    ANALYZING = "ANALYZING"
    EVALUATING = "EVALUATING"
    REPORTING = "REPORTING"
    DONE = "DONE"


class Status(StrEnum):
    ACTIVE = "ACTIVE"
    FINISHED = "FINISHED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class StopReason(StrEnum):
    OBJECTIVE_REACHED = "OBJECTIVE_REACHED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    NO_FEASIBLE_EXPERIMENT = "NO_FEASIBLE_EXPERIMENT"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
    CANCELLED = "CANCELLED"
    FAILURE = "FAILURE"
    REQUEST_REJECTED = "REQUEST_REJECTED"


WAITING_PHASES = frozenset({Phase.NEEDS_INPUT, Phase.AWAITING_APPROVAL})  # waiting for the user
WORKING_PHASES = frozenset(set(Phase) - WAITING_PHASES - {Phase.DONE})  # the runner claims these

FINAL_STATUS: dict[StopReason, Status] = {
    StopReason.OBJECTIVE_REACHED: Status.FINISHED,
    StopReason.BUDGET_EXHAUSTED: Status.FINISHED,
    StopReason.NO_FEASIBLE_EXPERIMENT: Status.FINISHED,
    StopReason.INSUFFICIENT_INFORMATION: Status.FINISHED,
    StopReason.CANCELLED: Status.CANCELLED,
    StopReason.FAILURE: Status.FAILED,
    StopReason.REQUEST_REJECTED: Status.FAILED,
}

# Planning branch (A) and provisioning branch (B) states inside PREPARING
PLANNING_STATES = ("PLANNING", "POLICY_CHECK", "DEFERRED", "AUTHORIZED", "STOPPED", "FAILED")
PROVISIONING_STATES = ("GENERATING", "VALIDATING", "DEPLOYING", "READY", "FAILED", "CANCELLED")
