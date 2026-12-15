import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampUUIDMixin, utc_now
from app.models.ticket import ServiceTicket
from app.models.user import User


class RunState(StrEnum):
    RECEIVED = "received"
    CLASSIFIED = "classified"
    GATHERING = "gathering"
    PROPOSED = "proposed"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"


class ToolCallStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    DENIED = "denied"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    EDITED_APPROVED = "edited_approved"


class ExecutionStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class AuditActorType(StrEnum):
    SYSTEM = "system"
    MODEL = "model"
    USER = "user"


class AgentRun(TimestampUUIDMixin, Base):
    """Workflow run tracking triage, live RAG/ticket gathering, HITL approval, and execution."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint(
            "requester_id",
            "idempotency_key",
            name="uq_agent_runs_requester_idempotency_key",
        ),
        CheckConstraint(
            "state IN ('received', 'classified', 'gathering', 'proposed', "
            "'awaiting_approval', 'approved', 'rejected', 'executing', "
            "'completed', 'failed', 'needs_manual_review')",
            name="ck_agent_runs_state",
        ),
        Index("ix_agent_runs_requester_id_created_at", "requester_id", "created_at"),
        Index("ix_agent_runs_state_created_at", "state", "created_at"),
    )

    requester_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("service_tickets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=RunState.RECEIVED.value,
        server_default=RunState.RECEIVED.value,
    )
    classification: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    gathered_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    proposed_action: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    final_action: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requester: Mapped[User] = relationship("User", foreign_keys=[requester_id])
    ticket: Mapped[ServiceTicket | None] = relationship("ServiceTicket", foreign_keys=[ticket_id])


class AgentToolCall(TimestampUUIDMixin, Base):
    """Recorded tool invocation (allowed, failed, or denied) during an agent run."""

    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'error', 'denied')", name="ck_agent_tool_calls_status"
        ),
        CheckConstraint("attempt >= 1", name="ck_agent_tool_calls_attempt_positive"),
        Index("ix_agent_tool_calls_run_id_created_at", "run_id", "created_at"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    input: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempt: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    run: Mapped[AgentRun] = relationship("AgentRun", foreign_keys=[run_id])


class AgentApproval(TimestampUUIDMixin, Base):
    """Human decision for a proposed workflow action (at most one per run)."""

    __tablename__ = "agent_approvals"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved', 'rejected', 'edited_approved')",
            name="ck_agent_approvals_decision",
        ),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_action: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    run: Mapped[AgentRun] = relationship("AgentRun", foreign_keys=[run_id])
    reviewer: Mapped[User] = relationship("User", foreign_keys=[reviewer_id])


class AgentExecution(TimestampUUIDMixin, Base):
    """Idempotent side-effect execution record (unique per run and execution_key)."""

    __tablename__ = "agent_executions"
    __table_args__ = (
        CheckConstraint("status IN ('succeeded', 'failed')", name="ck_agent_executions_status"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    execution_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    run: Mapped[AgentRun] = relationship("AgentRun", foreign_keys=[run_id])


class AgentAuditLog(Base):
    """Append-only audit trail for workflow state changes, tool calls, approvals, and execution."""

    __tablename__ = "agent_audit_log"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('system', 'model', 'user')",
            name="ck_agent_audit_log_actor_type",
        ),
        Index("ix_agent_audit_log_run_id_created_at", "run_id", "created_at"),
        Index("ix_agent_audit_log_event_created_at", "event", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        nullable=False,
    )

    run: Mapped[AgentRun] = relationship("AgentRun", foreign_keys=[run_id])
    actor: Mapped[User | None] = relationship("User", foreign_keys=[actor_id])
