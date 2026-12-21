"""Single-use execution of an approved ticket reply requested over MCP."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utc_now
from app.models.ticket import TicketComment
from app.models.user import User, UserRole
from app.models.workflow import (
    AgentApproval,
    AgentExecution,
    AgentRun,
    ApprovalDecision,
    AuditActorType,
    ExecutionStatus,
    RunState,
)
from app.schemas.ticket import TicketCommentCreate
from app.services import ticket_service
from app.services.audit_service import record_audit_event, transition_and_audit
from app.services.execution_service import build_execution_key
from app.tools.schemas import ActionToolName


def _denied(code: str, status_code: int, message: str) -> AppError:
    return AppError(status_code=status_code, code=code, message=message)


def post_approved_reply(
    db: Session,
    *,
    run_id: uuid.UUID,
    ticket_id: uuid.UUID,
    body: str,
    actor: User,
) -> TicketComment:
    """Post exactly the approved reply to exactly the approved ticket, at most once.

    The run row stays locked until the comment, execution record and state change
    are committed together.
    """
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    approval = db.scalar(select(AgentApproval).where(AgentApproval.run_id == run_id))
    if (
        run is None
        or approval is None
        or approval.decision
        not in {ApprovalDecision.APPROVED.value, ApprovalDecision.EDITED_APPROVED.value}
    ):
        raise _denied("APPROVAL_REQUIRED", 403, "No approved decision exists for this reference.")

    if actor.id != approval.reviewer_id and actor.role != UserRole.ADMIN.value:
        raise _denied("FORBIDDEN", 403, "Only the approving reviewer or an admin may execute.")

    reviewer = db.get(User, approval.reviewer_id)
    if reviewer is None or not reviewer.is_active or not ticket_service.is_ops_staff(reviewer):
        raise _denied("APPROVAL_REQUIRED", 403, "The approver is no longer authorized.")

    execution = db.scalar(select(AgentExecution).where(AgentExecution.run_id == run_id))
    if execution is not None and execution.status == ExecutionStatus.SUCCEEDED.value:
        raise _denied("APPROVAL_ALREADY_USED", 409, "This approval has already been used.")
    if run.state != RunState.APPROVED.value:
        raise _denied("RUN_NOT_EXECUTABLE", 409, "The run is not awaiting execution.")

    action = run.final_action or {}
    arguments = action.get("arguments") or {}
    if (
        action.get("action_type") != ActionToolName.SEND_REPLY_DRAFT.value
        or arguments.get("request_id") != str(ticket_id)
        or arguments.get("text") != body
    ):
        raise _denied(
            "APPROVAL_MISMATCH", 403, "Ticket or reply text differs from what was approved."
        )

    transition_and_audit(
        db, run, RunState.EXECUTING, actor_type=AuditActorType.USER, actor_id=actor.id
    )
    comment = ticket_service.add_comment(
        db,
        ticket_id=ticket_id,
        payload=TicketCommentCreate(body=body, is_internal=False),
        current_user=reviewer,
        commit=False,
    )
    now = utc_now()
    if execution is None:
        execution = AgentExecution(run_id=run.id, execution_key=build_execution_key(run.id))
        db.add(execution)
    execution.action_type = ActionToolName.SEND_REPLY_DRAFT.value
    execution.payload = dict(arguments)
    execution.status = ExecutionStatus.SUCCEEDED.value
    execution.result = {"comment_id": str(comment.id), "channel": "mcp"}
    execution.executed_at = now
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=AuditActorType.USER,
        actor_id=actor.id,
        event="action_executed",
        details={"channel": "mcp", "execution_key": execution.execution_key},
    )
    transition_and_audit(db, run, RunState.COMPLETED, completed_at=now)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _denied("APPROVAL_ALREADY_USED", 409, "This approval has already been used.") from exc
    return comment
