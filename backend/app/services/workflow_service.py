import uuid
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.llm.base import LLMClient
from app.models.ticket import ServiceTicket
from app.models.user import User, UserRole
from app.models.workflow import (
    AgentApproval,
    AgentExecution,
    AgentRun,
    AgentToolCall,
    ApprovalDecision,
    AuditActorType,
    ExecutionStatus,
    RunState,
)
from app.schemas.run import ApproveRunRequest, RejectRunRequest
from app.services import approval_service, langgraph_workflow
from app.services.audit_service import record_audit_event, transition_and_audit
from app.services.state_machine import validate_transition
from app.tools.registry import ToolRegistry

INCOMPLETE_PRE_APPROVAL_STATES = (
    RunState.RECEIVED.value,
    RunState.CLASSIFIED.value,
    RunState.GATHERING.value,
    RunState.PROPOSED.value,
)


def create_or_get_run(
    db: Session,
    *,
    requester: User,
    input_text: str,
    idempotency_key: str,
    ticket_id: uuid.UUID | None = None,
) -> tuple[AgentRun, bool]:
    """Create a workflow run or return the existing run for (requester, idempotency_key)."""
    cleaned_key = idempotency_key.strip()
    if not cleaned_key:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Idempotency-Key header cannot be blank.",
        )

    if ticket_id is not None:
        ticket = db.get(ServiceTicket, ticket_id)
        if ticket is None:
            raise AppError(
                status_code=404,
                code="TICKET_NOT_FOUND",
                message="Ticket not found.",
            )
        if current_user_forbidden := (
            requester.role == UserRole.USER.value and ticket.created_by != requester.id
        ):
            _ = current_user_forbidden
            raise AppError(
                status_code=403,
                code="FORBIDDEN",
                message="You cannot trigger an AI run on another user's ticket.",
            )

    existing = db.scalar(
        select(AgentRun).where(
            AgentRun.requester_id == requester.id,
            AgentRun.idempotency_key == cleaned_key,
        )
    )
    if existing is not None:
        return existing, False

    run = AgentRun(
        requester_id=requester.id,
        ticket_id=ticket_id,
        input_text=input_text,
        state=RunState.RECEIVED.value,
        idempotency_key=cleaned_key,
    )
    db.add(run)
    try:
        db.flush()
        record_audit_event(
            db,
            run_id=run.id,
            actor_type=AuditActorType.USER,
            actor_id=requester.id,
            event="run_created",
            details={
                "state": RunState.RECEIVED.value,
                "idempotency_key": cleaned_key,
                "ticket_id": str(ticket_id) if ticket_id else None,
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = db.scalar(
            select(AgentRun).where(
                AgentRun.requester_id == requester.id,
                AgentRun.idempotency_key == cleaned_key,
            )
        )
        if winner is not None:
            return winner, False
        raise

    db.refresh(run)
    return run, True


def list_runs(
    db: Session,
    *,
    current_user: User,
    state: RunState | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[AgentRun], int]:
    """List workflow runs with role-based filtering and pagination."""
    filters = []
    if current_user.role == UserRole.USER.value:
        filters.append(AgentRun.requester_id == current_user.id)
    if state is not None:
        filters.append(AgentRun.state == state.value)

    total = int(db.scalar(select(func.count(AgentRun.id)).where(*filters)) or 0)
    items = list(
        db.scalars(
            select(AgentRun)
            .where(*filters)
            .order_by(AgentRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def get_run_with_related(
    db: Session,
    *,
    run_id: uuid.UUID,
    current_user: User,
) -> tuple[AgentRun, list[AgentToolCall], AgentApproval | None, AgentExecution | None]:
    """Fetch a run and its related tool calls, approval, and execution with ownership check."""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    if current_user.role == UserRole.USER.value and run.requester_id != current_user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="You do not have access to this workflow run.",
        )

    tool_calls = list(
        db.scalars(
            select(AgentToolCall)
            .where(AgentToolCall.run_id == run.id)
            .order_by(AgentToolCall.created_at.asc())
        ).all()
    )
    approval = db.scalar(select(AgentApproval).where(AgentApproval.run_id == run.id))
    execution = db.scalar(select(AgentExecution).where(AgentExecution.run_id == run.id))
    return run, tool_calls, approval, execution


def advance_run(
    run_id: uuid.UUID,
    *,
    db: Session,
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
) -> AgentRun:
    """Advance a run via LangGraph and pause at awaiting_approval."""
    return langgraph_workflow.run_pre_approval_graph(
        run_id,
        db=db,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )


def decide_and_resume_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    reviewer: User,
    action: Literal["approve", "reject"],
    settings: Settings,
    llm_client: LLMClient,
    registry: ToolRegistry | None = None,
    approve_payload: ApproveRunRequest | None = None,
    reject_payload: RejectRunRequest | None = None,
) -> AgentRun:
    """Record a human decision and resume the LangGraph checkpoint."""
    if action == "approve":
        run = approval_service.approve_run(
            db,
            run_id=run_id,
            reviewer=reviewer,
            payload=approve_payload or ApproveRunRequest(),
            settings=settings,
        )
        decision: Literal["approved", "edited_approved", "rejected"] = (
            "edited_approved"
            if approve_payload is not None and approve_payload.edited_action is not None
            else "approved"
        )
    else:
        run = approval_service.reject_run(
            db,
            run_id=run_id,
            reviewer=reviewer,
            payload=reject_payload or RejectRunRequest(),
        )
        decision = "rejected"

    return langgraph_workflow.resume_after_decision_graph(
        run.id,
        decision=decision,
        db=db,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )


def retry_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    actor: User,
    settings: Settings,
    llm_client: LLMClient,
    registry: ToolRegistry | None = None,
) -> AgentRun:
    """Retry a failed workflow run safely depending on whether approval already happened."""
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    if run.state != RunState.FAILED.value:
        validate_transition(run.state, RunState.RECEIVED)

    existing_exec = db.scalar(select(AgentExecution).where(AgentExecution.run_id == run.id))
    approval = db.scalar(select(AgentApproval).where(AgentApproval.run_id == run.id))

    if existing_exec is not None and existing_exec.status == ExecutionStatus.SUCCEEDED.value:
        raise AppError(
            status_code=409,
            code="ALREADY_EXECUTED",
            message="This workflow run already executed successfully.",
        )

    if approval is not None and approval.decision in {
        ApprovalDecision.APPROVED.value,
        ApprovalDecision.EDITED_APPROVED.value,
    }:
        record_audit_event(
            db,
            run_id=run.id,
            actor_type=AuditActorType.USER,
            actor_id=actor.id,
            event="run_retry_requested",
            details={"mode": "execution"},
        )
        transition_and_audit(
            db, run, RunState.APPROVED, actor_type=AuditActorType.USER, actor_id=actor.id
        )
        db.commit()
        decision: Literal["approved", "edited_approved"] = (
            "edited_approved"
            if approval.decision == ApprovalDecision.EDITED_APPROVED.value
            else "approved"
        )
        return langgraph_workflow.resume_after_decision_graph(
            run.id,
            decision=decision,
            db=db,
            llm_client=llm_client,
            settings=settings,
            registry=registry,
        )

    record_audit_event(
        db,
        run_id=run.id,
        actor_type=AuditActorType.USER,
        actor_id=actor.id,
        event="run_retry_requested",
        details={"mode": "pre_approval"},
    )
    run.classification = None
    run.gathered_context = None
    run.proposed_action = None
    run.final_action = None
    transition_and_audit(
        db, run, RunState.RECEIVED, actor_type=AuditActorType.USER, actor_id=actor.id
    )
    db.commit()
    return advance_run(
        run.id,
        db=db,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )
