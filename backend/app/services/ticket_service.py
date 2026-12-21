import csv
import io
import uuid
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import ColumnElement, case, func, not_, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session, joinedload

from app.core.cache import DashboardStatsCache
from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.llm.base import LLMClient, LLMUnavailableError, Message
from app.models.ticket import (
    ServiceTicket,
    TicketActivity,
    TicketActivityAction,
    TicketCategory,
    TicketComment,
    TicketPriority,
    TicketStatus,
)
from app.models.user import User, UserRole
from app.schemas.ticket import (
    DailyTicketCount,
    TicketCommentCreate,
    TicketCreate,
    TicketDashboardStatsResponse,
    TicketResponse,
    TicketSort,
    TicketUpdate,
    TriageSuggestRequest,
    TriageSuggestResponse,
)
from app.services.sla_service import (
    compute_due_at,
    compute_is_overdue,
    sql_active_overdue_filter,
    sql_sla_breached_expr,
)

ALLOWED_STATUS_TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.OPEN: {TicketStatus.IN_PROGRESS},
    TicketStatus.IN_PROGRESS: {TicketStatus.RESOLVED},
    TicketStatus.RESOLVED: {TicketStatus.CLOSED, TicketStatus.IN_PROGRESS},
    TicketStatus.CLOSED: set(),
}

STAFF_ROLES = frozenset({UserRole.ADMIN.value, UserRole.REVIEWER.value})
TRIAGE_PROMPT_PATH = Path(__file__).resolve().parent.parent / "llm" / "prompts" / "triage_ticket.md"


def is_ops_staff(user: User) -> bool:
    """Return True for admin or reviewer roles permitted to triage and handle tickets."""
    return user.role in STAFF_ROLES


def serialize_ticket(ticket: ServiceTicket) -> TicketResponse:
    """Convert a ServiceTicket ORM object into a response schema with computed SLA fields."""
    due_at = compute_due_at(ticket.priority, ticket.created_at)
    is_overdue = compute_is_overdue(ticket.priority, ticket.status, ticket.created_at)
    return TicketResponse(
        id=ticket.id,
        title=ticket.title,
        description=ticket.description,
        category=TicketCategory(ticket.category),
        priority=TicketPriority(ticket.priority),
        status=TicketStatus(ticket.status),
        created_by=ticket.created_by,
        assigned_to=ticket.assigned_to,
        resolved_at=ticket.resolved_at,
        due_at=due_at,
        is_overdue=is_overdue,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so user search terms match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _order_by_clauses(sort: TicketSort) -> tuple[Any, ...]:
    if sort == TicketSort.CREATED_AT_ASC:
        return (ServiceTicket.created_at.asc(), ServiceTicket.id.asc())
    if sort == TicketSort.UPDATED_AT_DESC:
        return (ServiceTicket.updated_at.desc(), ServiceTicket.id.asc())
    if sort == TicketSort.PRIORITY_DESC:
        priority_rank = case(
            (ServiceTicket.priority == TicketPriority.URGENT.value, 4),
            (ServiceTicket.priority == TicketPriority.HIGH.value, 3),
            (ServiceTicket.priority == TicketPriority.MEDIUM.value, 2),
            else_=1,
        )
        return (priority_rank.desc(), ServiceTicket.created_at.desc(), ServiceTicket.id.asc())
    return (ServiceTicket.created_at.desc(), ServiceTicket.id.asc())


def create_ticket(
    db: Session,
    *,
    payload: TicketCreate,
    current_user: User,
    cache: DashboardStatsCache | None = None,
) -> ServiceTicket:
    """Create a new service ticket and audit log entry atomically."""
    ticket = ServiceTicket(
        title=payload.title,
        description=payload.description,
        category=payload.category.value,
        priority=payload.priority.value,
        status=TicketStatus.OPEN.value,
        created_by=current_user.id,
    )
    db.add(ticket)
    db.flush()
    db.add(
        TicketActivity(
            ticket_id=ticket.id,
            actor_id=current_user.id,
            action=TicketActivityAction.CREATED.value,
            details={
                "title": ticket.title,
                "category": ticket.category,
                "priority": ticket.priority,
                "status": ticket.status,
            },
        )
    )
    db.commit()
    db.refresh(ticket)
    if cache is not None:
        cache.invalidate()
    return ticket


def _build_ticket_filters(
    *,
    current_user: User,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assigned_to: uuid.UUID | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    q: str | None = None,
) -> list[ColumnElement[bool]]:
    filters: list[ColumnElement[bool]] = []
    if not is_ops_staff(current_user):
        filters.append(ServiceTicket.created_by == current_user.id)
    if status is not None:
        filters.append(ServiceTicket.status == status.value)
    if priority is not None:
        filters.append(ServiceTicket.priority == priority.value)
    if category is not None:
        filters.append(ServiceTicket.category == category.value)
    if unassigned:
        filters.append(ServiceTicket.assigned_to.is_(None))
    elif assigned_to is not None:
        filters.append(ServiceTicket.assigned_to == assigned_to)
    if overdue:
        filters.append(sql_active_overdue_filter())
    if q is not None and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        filters.append(
            or_(
                ServiceTicket.title.ilike(pattern, escape="\\"),
                ServiceTicket.description.ilike(pattern, escape="\\"),
            )
        )
    return filters


def list_tickets(
    db: Session,
    *,
    current_user: User,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assigned_to: uuid.UUID | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    q: str | None = None,
    sort: TicketSort = TicketSort.CREATED_AT_DESC,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[ServiceTicket], int]:
    """List tickets visible to current_user with SQL filtering, search, sort, and pagination."""
    filters = _build_ticket_filters(
        current_user=current_user,
        status=status,
        priority=priority,
        category=category,
        assigned_to=assigned_to,
        unassigned=unassigned,
        overdue=overdue,
        q=q,
    )
    total = db.scalar(select(func.count()).select_from(ServiceTicket).where(*filters)) or 0
    items = list(
        db.scalars(
            select(ServiceTicket)
            .where(*filters)
            .order_by(*_order_by_clauses(sort))
            .limit(limit)
            .offset(offset)
        )
    )
    return items, int(total)


def get_ticket_for_user(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    current_user: User,
) -> ServiceTicket:
    """Fetch a single ticket enforcing ownership unless the caller is ops staff."""
    ticket = db.get(ServiceTicket, ticket_id)
    if ticket is None:
        raise AppError(
            status_code=404,
            code="TICKET_NOT_FOUND",
            message="Ticket not found.",
        )
    if not is_ops_staff(current_user) and ticket.created_by != current_user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="You do not have permission to view this ticket.",
        )
    return ticket


def _validate_status_transition(current_status: TicketStatus, next_status: TicketStatus) -> None:
    if next_status == current_status:
        return
    if next_status not in ALLOWED_STATUS_TRANSITIONS[current_status]:
        raise AppError(
            status_code=409,
            code="INVALID_STATUS_TRANSITION",
            message=(
                f"Cannot transition ticket from '{current_status.value}' to '{next_status.value}'."
            ),
        )


def update_ticket(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    payload: TicketUpdate,
    current_user: User,
    cache: DashboardStatsCache | None = None,
) -> ServiceTicket:
    """Apply role-aware updates and status transitions with same-transaction audit logs."""
    ticket = get_ticket_for_user(db, ticket_id=ticket_id, current_user=current_user)
    staff = is_ops_staff(current_user)
    fields_set = payload.model_fields_set

    if not staff and (fields_set != {"status"} or payload.status != TicketStatus.CLOSED):
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Standard users can only close their own tickets.",
        )

    if "assigned_to" in fields_set:
        if payload.assigned_to is not None:
            assignee = db.get(User, payload.assigned_to)
            if assignee is None:
                raise AppError(
                    status_code=404,
                    code="USER_NOT_FOUND",
                    message="Assignee user not found.",
                )
            if assignee.role not in STAFF_ROLES or not assignee.is_active:
                raise AppError(
                    status_code=422,
                    code="INVALID_ASSIGNEE",
                    message="Tickets can only be assigned to an active reviewer or admin.",
                )
        old_assigned = ticket.assigned_to
        if payload.assigned_to != old_assigned:
            ticket.assigned_to = payload.assigned_to
            db.add(
                TicketActivity(
                    ticket_id=ticket.id,
                    actor_id=current_user.id,
                    action=TicketActivityAction.ASSIGNED.value,
                    details={
                        "old": str(old_assigned) if old_assigned else None,
                        "new": str(payload.assigned_to) if payload.assigned_to else None,
                    },
                )
            )

    if payload.priority is not None and payload.priority.value != ticket.priority:
        old_priority = ticket.priority
        ticket.priority = payload.priority.value
        db.add(
            TicketActivity(
                ticket_id=ticket.id,
                actor_id=current_user.id,
                action=TicketActivityAction.PRIORITY_CHANGED.value,
                details={"old": old_priority, "new": payload.priority.value},
            )
        )

    if payload.category is not None and payload.category.value != ticket.category:
        old_category = ticket.category
        ticket.category = payload.category.value
        db.add(
            TicketActivity(
                ticket_id=ticket.id,
                actor_id=current_user.id,
                action=TicketActivityAction.CATEGORY_CHANGED.value,
                details={"old": old_category, "new": payload.category.value},
            )
        )

    if payload.status is not None:
        current_status = TicketStatus(ticket.status)
        _validate_status_transition(current_status, payload.status)
        if payload.status != current_status:
            ticket.status = payload.status.value
            if payload.status == TicketStatus.RESOLVED:
                ticket.resolved_at = utc_now()
            elif (
                current_status == TicketStatus.RESOLVED
                and payload.status == TicketStatus.IN_PROGRESS
            ):
                ticket.resolved_at = None
            db.add(
                TicketActivity(
                    ticket_id=ticket.id,
                    actor_id=current_user.id,
                    action=TicketActivityAction.STATUS_CHANGED.value,
                    details={"old": current_status.value, "new": payload.status.value},
                )
            )

    db.commit()
    db.refresh(ticket)
    if cache is not None:
        cache.invalidate()
    return ticket


def add_comment(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    payload: TicketCommentCreate,
    current_user: User,
    commit: bool = True,
) -> TicketComment:
    """Add a public comment or internal staff note and record an audit activity row."""
    get_ticket_for_user(db, ticket_id=ticket_id, current_user=current_user)
    if payload.is_internal and not is_ops_staff(current_user):
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Only reviewers or administrators can add internal notes.",
        )

    comment = TicketComment(
        ticket_id=ticket_id,
        author_id=current_user.id,
        body=payload.body,
        is_internal=payload.is_internal,
    )
    db.add(comment)
    db.flush()

    details: dict[str, Any] = {"comment_id": str(comment.id)}
    if comment.is_internal:
        details["is_internal"] = True

    db.add(
        TicketActivity(
            ticket_id=ticket_id,
            actor_id=current_user.id,
            action=TicketActivityAction.COMMENTED.value,
            details=details,
        )
    )
    if not commit:
        db.flush()
        return comment
    db.commit()
    db.refresh(comment)
    _ = comment.author
    return comment


def list_comments(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    current_user: User,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[TicketComment], int]:
    """List chronological comments, hiding internal notes from standard users in SQL."""
    get_ticket_for_user(db, ticket_id=ticket_id, current_user=current_user)
    filters = [TicketComment.ticket_id == ticket_id]
    if not is_ops_staff(current_user):
        filters.append(TicketComment.is_internal.is_(False))

    total = db.scalar(select(func.count()).select_from(TicketComment).where(*filters)) or 0
    items = list(
        db.scalars(
            select(TicketComment)
            .options(joinedload(TicketComment.author))
            .where(*filters)
            .order_by(TicketComment.created_at.asc(), TicketComment.id.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, int(total)


def list_activity(
    db: Session,
    *,
    ticket_id: uuid.UUID,
    current_user: User,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[TicketActivity], int]:
    """List chronological audit activity, hiding internal note events from standard users."""
    get_ticket_for_user(db, ticket_id=ticket_id, current_user=current_user)
    filters = [TicketActivity.ticket_id == ticket_id]
    if not is_ops_staff(current_user):
        filters.append(not_(TicketActivity.details.contains({"is_internal": True})))

    total = db.scalar(select(func.count()).select_from(TicketActivity).where(*filters)) or 0
    items = list(
        db.scalars(
            select(TicketActivity)
            .options(joinedload(TicketActivity.actor))
            .where(*filters)
            .order_by(TicketActivity.created_at.asc(), TicketActivity.id.asc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, int(total)


def sanitize_csv_cell(value: str) -> str:
    """Neutralize leading spreadsheet formula triggers (=, +, -, @, tab, CR)."""
    if not value:
        return value
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r")):
        return f"'{value}"
    return value


def export_tickets_csv(
    db: Session,
    *,
    current_user: User,
    status: TicketStatus | None = None,
    priority: TicketPriority | None = None,
    category: TicketCategory | None = None,
    assigned_to: uuid.UUID | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    q: str | None = None,
    sort: TicketSort = TicketSort.CREATED_AT_DESC,
    limit: int = 500,
) -> str:
    """Export filtered tickets as formula-safe CSV (never exports internal notes or emails)."""
    items, _ = list_tickets(
        db,
        current_user=current_user,
        status=status,
        priority=priority,
        category=category,
        assigned_to=assigned_to,
        unassigned=unassigned,
        overdue=overdue,
        q=q,
        sort=sort,
        limit=min(max(limit, 1), 500),
        offset=0,
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "title",
            "category",
            "priority",
            "status",
            "is_overdue",
            "due_at",
            "created_at",
            "resolved_at",
        ]
    )
    for ticket in items:
        due_at = compute_due_at(ticket.priority, ticket.created_at)
        is_overdue = compute_is_overdue(ticket.priority, ticket.status, ticket.created_at)
        writer.writerow(
            [
                str(ticket.id),
                sanitize_csv_cell(ticket.title),
                ticket.category,
                ticket.priority,
                ticket.status,
                str(is_overdue).lower(),
                due_at.isoformat(),
                ticket.created_at.isoformat(),
                ticket.resolved_at.isoformat() if ticket.resolved_at is not None else "",
            ]
        )
    return output.getvalue()


def _grouped_counts(
    db: Session,
    column: InstrumentedAttribute[str],
    enum_cls: type[StrEnum],
) -> dict[str, int]:
    counts = {member.value: 0 for member in enum_cls}
    rows = db.execute(select(column, func.count()).group_by(column)).all()
    for key, count in rows:
        counts[str(key)] = int(count)
    return counts


def get_dashboard_stats(
    db: Session,
    *,
    cache: DashboardStatsCache | None = None,
) -> TicketDashboardStatsResponse:
    """Compute aggregate ticket and SLA metrics in Postgres with optional Redis caching."""
    if cache is not None:
        cached = cache.get()
        if cached is not None:
            return cached

    total_tickets = int(db.scalar(select(func.count()).select_from(ServiceTicket)) or 0)
    by_status = _grouped_counts(db, ServiceTicket.status, TicketStatus)
    by_priority = _grouped_counts(db, ServiceTicket.priority, TicketPriority)
    by_category = _grouped_counts(db, ServiceTicket.category, TicketCategory)

    avg_seconds = db.scalar(
        select(
            func.avg(func.extract("epoch", ServiceTicket.resolved_at - ServiceTicket.created_at))
        ).where(ServiceTicket.resolved_at.is_not(None))
    )
    avg_resolution_hours = (
        round(float(avg_seconds) / 3600.0, 2) if avg_seconds is not None else None
    )

    today_utc = datetime.now(UTC).date()
    start_day = today_utc - timedelta(days=13)
    start_dt = datetime.combine(start_day, time.min, tzinfo=UTC)
    day_expr = func.date(func.timezone("UTC", ServiceTicket.created_at))
    daily_rows = db.execute(
        select(day_expr.label("day"), func.count())
        .where(ServiceTicket.created_at >= start_dt)
        .group_by(day_expr)
    ).all()
    counts_by_day: dict[date, int] = {row[0]: int(row[1]) for row in daily_rows}
    created_last_14_days = [
        DailyTicketCount(
            date=start_day + timedelta(days=offset),
            count=counts_by_day.get(start_day + timedelta(days=offset), 0),
        )
        for offset in range(14)
    ]

    overdue_tickets = int(
        db.scalar(
            select(func.count()).select_from(ServiceTicket).where(sql_active_overdue_filter())
        )
        or 0
    )
    breached_tickets = int(
        db.scalar(select(func.count()).select_from(ServiceTicket).where(sql_sla_breached_expr()))
        or 0
    )
    sla_compliance_rate = (
        round(((total_tickets - breached_tickets) / total_tickets) * 100.0, 1)
        if total_tickets > 0
        else 100.0
    )

    stats = TicketDashboardStatsResponse(
        total_tickets=total_tickets,
        overdue_tickets=overdue_tickets,
        sla_compliance_rate=sla_compliance_rate,
        avg_resolution_hours=avg_resolution_hours,
        by_status=by_status,
        by_priority=by_priority,
        by_category=by_category,
        created_last_14_days=created_last_14_days,
    )
    if cache is not None:
        cache.set(stats)
    return stats


@lru_cache
def load_triage_prompt() -> str:
    """Load the versioned ticket triage system prompt from disk."""
    return TRIAGE_PROMPT_PATH.read_text(encoding="utf-8").strip()


def suggest_ticket_triage(
    *,
    payload: TriageSuggestRequest,
    llm_client: LLMClient,
    settings: Settings,
) -> TriageSuggestResponse:
    """Generate editable category, priority, and summary suggestions via LLMClient."""
    safe_title = payload.title.replace("</user_request>", "&lt;/user_request&gt;")
    safe_desc = payload.description.replace("</user_request>", "&lt;/user_request&gt;")
    user_message = f"<user_request>\nTitle: {safe_title}\nDescription: {safe_desc}\n</user_request>"

    try:
        result = llm_client.generate(
            system=load_triage_prompt(),
            messages=[Message(role="user", content=user_message)],
            response_schema=TriageSuggestResponse,
            timeout_s=settings.llm_timeout_seconds,
        )
    except LLMUnavailableError as exc:
        raise AppError(
            status_code=503,
            code="AI_UNAVAILABLE",
            message="Suggestion unavailable, please fill in manually.",
        ) from exc

    if not isinstance(result.parsed, TriageSuggestResponse):
        raise AppError(
            status_code=503,
            code="AI_UNAVAILABLE",
            message="Suggestion unavailable, please fill in manually.",
        )

    return result.parsed
