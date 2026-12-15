from datetime import datetime

from app.core.errors import AppError
from app.models.workflow import AgentRun, RunState

ALLOWED_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    RunState.RECEIVED: frozenset(
        {RunState.CLASSIFIED, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.CLASSIFIED: frozenset(
        {RunState.GATHERING, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.GATHERING: frozenset(
        {RunState.PROPOSED, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.PROPOSED: frozenset(
        {RunState.AWAITING_APPROVAL, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.AWAITING_APPROVAL: frozenset({RunState.APPROVED, RunState.REJECTED, RunState.FAILED}),
    RunState.APPROVED: frozenset({RunState.EXECUTING, RunState.FAILED}),
    RunState.EXECUTING: frozenset({RunState.COMPLETED, RunState.FAILED}),
    RunState.FAILED: frozenset({RunState.RECEIVED, RunState.APPROVED}),
    RunState.COMPLETED: frozenset(),
    RunState.REJECTED: frozenset(),
    RunState.NEEDS_MANUAL_REVIEW: frozenset(),
}


class InvalidStateTransitionError(AppError):
    """Raised when a workflow run attempts an illegal state transition."""

    def __init__(
        self,
        *,
        current_state: str,
        target_state: str,
        allowed_states: list[str] | None = None,
    ) -> None:
        super().__init__(
            status_code=409,
            code="INVALID_STATE_TRANSITION",
            message=f"Cannot transition run from '{current_state}' to '{target_state}'.",
            details={
                "current_state": current_state,
                "target_state": target_state,
                "allowed_states": allowed_states or [],
            },
        )


def parse_run_state(raw_state: str | RunState) -> RunState:
    if isinstance(raw_state, RunState):
        return raw_state
    return RunState(raw_state)


def validate_transition(
    current_state: str | RunState,
    target_state: str | RunState,
) -> RunState:
    current = parse_run_state(current_state)
    target = parse_run_state(target_state)
    allowed = ALLOWED_TRANSITIONS[current]
    if target not in allowed:
        raise InvalidStateTransitionError(
            current_state=current.value,
            target_state=target.value,
            allowed_states=sorted(s.value for s in allowed),
        )
    return target


def transition_run_state(
    run: AgentRun,
    target_state: str | RunState,
    *,
    failure_reason: str | None = None,
    completed_at: datetime | None = None,
) -> AgentRun:
    target = validate_transition(run.state, target_state)
    run.state = target.value
    if target in {RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}:
        run.failure_reason = failure_reason
    elif target == RunState.RECEIVED:
        run.failure_reason = None
    if completed_at is not None:
        run.completed_at = completed_at
    return run
