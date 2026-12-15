from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, case, func, or_

from app.models.ticket import ServiceTicket, TicketPriority, TicketStatus

SLA_HOURS_BY_PRIORITY: dict[TicketPriority, int] = {
    TicketPriority.URGENT: 4,
    TicketPriority.HIGH: 24,
    TicketPriority.MEDIUM: 72,
    TicketPriority.LOW: 120,
}

ACTIVE_SLA_STATUSES = (TicketStatus.OPEN.value, TicketStatus.IN_PROGRESS.value)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def compute_due_at(priority: TicketPriority | str, created_at: datetime) -> datetime:
    """Calculate the SLA deadline timestamp from priority and creation time."""
    prio = priority if isinstance(priority, TicketPriority) else TicketPriority(priority)
    hours = SLA_HOURS_BY_PRIORITY[prio]
    return _as_utc(created_at) + timedelta(hours=hours)


def compute_is_overdue(
    priority: TicketPriority | str,
    status: TicketStatus | str,
    created_at: datetime,
    *,
    now: datetime | None = None,
) -> bool:
    """Return True when an active ticket has passed its SLA deadline."""
    st = status if isinstance(status, TicketStatus) else TicketStatus(status)
    if st in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
        return False
    ref_now = _as_utc(now) if now is not None else datetime.now(UTC)
    return ref_now > compute_due_at(priority, created_at)


def sql_due_at_expr() -> Any:
    """PostgreSQL SQL expression computing ServiceTicket SLA due timestamp."""
    sla_hours_case = case(
        (ServiceTicket.priority == TicketPriority.URGENT.value, 4),
        (ServiceTicket.priority == TicketPriority.HIGH.value, 24),
        (ServiceTicket.priority == TicketPriority.MEDIUM.value, 72),
        else_=120,
    )
    return ServiceTicket.created_at + func.make_interval(0, 0, 0, 0, sla_hours_case)


def sql_active_overdue_filter() -> ColumnElement[bool]:
    """PostgreSQL filter matching active tickets past their SLA deadline."""
    return and_(
        ServiceTicket.status.in_(ACTIVE_SLA_STATUSES),
        sql_due_at_expr() < func.now(),
    )


def sql_sla_breached_expr() -> ColumnElement[bool]:
    """PostgreSQL expression matching active overdue tickets or late-resolved tickets."""
    due_at = sql_due_at_expr()
    return or_(
        and_(ServiceTicket.status.in_(ACTIVE_SLA_STATUSES), due_at < func.now()),
        and_(ServiceTicket.resolved_at.is_not(None), ServiceTicket.resolved_at > due_at),
    )
