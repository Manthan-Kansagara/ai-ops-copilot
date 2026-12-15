import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utc_now
from app.models.user import User, UserRole
from app.models.workflow import AgentAuditLog, AgentRun, AuditActorType, RunState
from app.services.state_machine import transition_run_state


def record_audit_event(
    db: Session,
    *,
    run_id: uuid.UUID,
    actor_type: AuditActorType,
    event: str,
    actor_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AgentAuditLog:
    """Append an immutable audit log entry inside the current transaction."""
    now = utc_now()
    last_ts = db.info.get("_last_audit_ts")
    if isinstance(last_ts, datetime) and now <= last_ts:
        now = last_ts + timedelta(microseconds=1)
    db.info["_last_audit_ts"] = now

    entry = AgentAuditLog(
        run_id=run_id,
        actor_type=actor_type.value,
        actor_id=actor_id,
        event=event,
        details=details or {},
        created_at=now,
    )
    db.add(entry)
    return entry


def transition_and_audit(
    db: Session,
    run: AgentRun,
    target: RunState,
    *,
    actor_type: AuditActorType = AuditActorType.SYSTEM,
    actor_id: uuid.UUID | None = None,
    failure_reason: str | None = None,
    completed_at: datetime | None = None,
    extra_details: dict[str, Any] | None = None,
) -> AgentRun:
    """Transition run state via state machine and append a state_changed audit row."""
    from_state = run.state
    transition_run_state(
        run,
        target,
        failure_reason=failure_reason,
        completed_at=completed_at,
    )
    details: dict[str, Any] = {"from_state": from_state, "to_state": run.state}
    if extra_details:
        details.update(extra_details)
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=actor_type,
        actor_id=actor_id,
        event="state_changed",
        details=details,
    )
    return run


def list_run_audit(
    db: Session,
    *,
    run_id: uuid.UUID,
    current_user: User,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AgentAuditLog], int]:
    """List chronological audit entries for a run (enforcing requester ownership)."""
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

    total = (
        db.scalar(select(func.count(AgentAuditLog.id)).where(AgentAuditLog.run_id == run_id)) or 0
    )
    items = list(
        db.scalars(
            select(AgentAuditLog)
            .where(AgentAuditLog.run_id == run_id)
            .order_by(AgentAuditLog.created_at.asc(), AgentAuditLog.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)


def list_global_audit(
    db: Session,
    *,
    event: str | None = None,
    run_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AgentAuditLog], int]:
    """List audit entries globally (reviewer/admin only)."""
    filters = []
    if event is not None and event.strip():
        filters.append(AgentAuditLog.event == event.strip())
    if run_id is not None:
        filters.append(AgentAuditLog.run_id == run_id)

    total = db.scalar(select(func.count(AgentAuditLog.id)).where(*filters)) or 0
    items = list(
        db.scalars(
            select(AgentAuditLog)
            .where(*filters)
            .order_by(AgentAuditLog.created_at.desc(), AgentAuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)
