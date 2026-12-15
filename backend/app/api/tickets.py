import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    get_dashboard_cache,
    get_embedder,
    get_llm_client,
    get_reranker,
    require_admin,
    require_reviewer,
)
from app.core.cache import DashboardStatsCache
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import get_db
from app.llm.base import LLMClient
from app.llm.embeddings import Embedder
from app.models.ticket import TicketCategory, TicketPriority, TicketStatus
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.qa import KnowledgeSearchRequest, KnowledgeSearchResponse
from app.schemas.ticket import (
    TicketActivityResponse,
    TicketCommentCreate,
    TicketCommentResponse,
    TicketCreate,
    TicketDashboardStatsResponse,
    TicketResponse,
    TicketSort,
    TicketUpdate,
    TriageSuggestRequest,
    TriageSuggestResponse,
)
from app.services import qa_service, ticket_service
from app.services.reranker_service import Reranker

logger = get_logger("app.api.tickets")
router = APIRouter(prefix="/tickets", tags=["tickets"])

_initial_settings = get_settings()
triage_rate_limiter = SlidingWindowRateLimiter(
    max_requests=_initial_settings.ask_rate_limit_max_requests,
    window_seconds=_initial_settings.ask_rate_limit_window_seconds,
    redis_url=_initial_settings.redis_url,
)


def enforce_triage_rate_limit(
    current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    """Rate-limit ticket triage and deflection calls per user."""
    triage_rate_limiter.check(f"triage:{current_user.id}")


@router.post("", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: TicketCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    cache: Annotated[DashboardStatsCache, Depends(get_dashboard_cache)],
) -> TicketResponse:
    """Create a new service ticket with priority SLA tracking."""
    ticket = ticket_service.create_ticket(
        db,
        payload=payload,
        current_user=current_user,
        cache=cache,
    )
    return ticket_service.serialize_ticket(ticket)


@router.get("", response_model=PaginatedResponse[TicketResponse])
def list_tickets(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: Annotated[TicketPriority | None, Query()] = None,
    category: Annotated[TicketCategory | None, Query()] = None,
    assigned_to: Annotated[uuid.UUID | None, Query()] = None,
    unassigned: Annotated[bool, Query()] = False,
    overdue: Annotated[bool, Query()] = False,
    q: Annotated[str | None, Query(max_length=120)] = None,
    sort: Annotated[TicketSort, Query()] = TicketSort.CREATED_AT_DESC,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[TicketResponse]:
    """List service tickets scoped to current user (or full queue for ops staff)."""
    items, total = ticket_service.list_tickets(
        db,
        current_user=current_user,
        status=status_filter,
        priority=priority,
        category=category,
        assigned_to=assigned_to,
        unassigned=unassigned,
        overdue=overdue,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[ticket_service.serialize_ticket(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/deflect",
    response_model=KnowledgeSearchResponse,
    dependencies=[Depends(enforce_triage_rate_limit)],
)
def deflect_ticket(
    payload: KnowledgeSearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    reranker: Annotated[Reranker, Depends(get_reranker)],
) -> KnowledgeSearchResponse:
    """Query shared KB docs before ticket submission, falling back silently if AI is down."""
    try:
        return qa_service.search_shared_knowledge(
            db=db,
            query=payload.query,
            current_user=current_user,
            embedder=embedder,
            llm_client=llm_client,
            settings=settings,
            top_k=payload.top_k,
            include_answer=payload.include_answer,
            reranker=reranker,
        )
    except AppError as exc:
        logger.warning("ticket_deflection_fallback code=%s", exc.code)
        return KnowledgeSearchResponse(
            query=payload.query,
            abstained=True,
            answer=None,
            citations=[],
            latency_ms=0,
        )


@router.post(
    "/triage",
    response_model=TriageSuggestResponse,
    dependencies=[Depends(enforce_triage_rate_limit)],
)
def suggest_triage(
    payload: TriageSuggestRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
) -> TriageSuggestResponse:
    """Suggest editable category, priority, and summary for a draft ticket."""
    return ticket_service.suggest_ticket_triage(
        payload=payload,
        llm_client=llm_client,
        settings=settings,
    )


@router.get("/dashboard-stats", response_model=TicketDashboardStatsResponse)
def read_dashboard_stats(
    _staff_user: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    cache: Annotated[DashboardStatsCache, Depends(get_dashboard_cache)],
) -> TicketDashboardStatsResponse:
    """Return aggregate SLA and volume stats for reviewers and administrators."""
    return ticket_service.get_dashboard_stats(db, cache=cache)


@router.get("/export")
def export_tickets_csv(
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: Annotated[TicketPriority | None, Query()] = None,
    category: Annotated[TicketCategory | None, Query()] = None,
    assigned_to: Annotated[uuid.UUID | None, Query()] = None,
    unassigned: Annotated[bool, Query()] = False,
    overdue: Annotated[bool, Query()] = False,
    q: Annotated[str | None, Query(max_length=120)] = None,
    sort: Annotated[TicketSort, Query()] = TicketSort.CREATED_AT_DESC,
) -> Response:
    """Download filtered tickets as formula-neutralized CSV (admin only)."""
    csv_text = ticket_service.export_tickets_csv(
        db,
        current_user=admin_user,
        status=status_filter,
        priority=priority,
        category=category,
        assigned_to=assigned_to,
        unassigned=unassigned,
        overdue=overdue,
        q=q,
        sort=sort,
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="service_tickets_export.csv"'},
    )


@router.get("/{ticket_id}", response_model=TicketResponse)
def get_ticket(
    ticket_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TicketResponse:
    """Return a single accessible ticket."""
    ticket = ticket_service.get_ticket_for_user(
        db,
        ticket_id=ticket_id,
        current_user=current_user,
    )
    return ticket_service.serialize_ticket(ticket)


@router.patch("/{ticket_id}", response_model=TicketResponse)
def update_ticket(
    ticket_id: uuid.UUID,
    payload: TicketUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    cache: Annotated[DashboardStatsCache, Depends(get_dashboard_cache)],
) -> TicketResponse:
    """Update ticket status, assignment, priority, or category per caller role."""
    ticket = ticket_service.update_ticket(
        db,
        ticket_id=ticket_id,
        payload=payload,
        current_user=current_user,
        cache=cache,
    )
    return ticket_service.serialize_ticket(ticket)


@router.post(
    "/{ticket_id}/comments",
    response_model=TicketCommentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_comment(
    ticket_id: uuid.UUID,
    payload: TicketCommentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TicketCommentResponse:
    """Add a public comment or internal staff note to a ticket."""
    comment = ticket_service.add_comment(
        db,
        ticket_id=ticket_id,
        payload=payload,
        current_user=current_user,
    )
    return TicketCommentResponse.model_validate(comment)


@router.get("/{ticket_id}/comments", response_model=PaginatedResponse[TicketCommentResponse])
def list_comments(
    ticket_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[TicketCommentResponse]:
    """List visible comments on a ticket."""
    items, total = ticket_service.list_comments(
        db,
        ticket_id=ticket_id,
        current_user=current_user,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[TicketCommentResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{ticket_id}/activity", response_model=PaginatedResponse[TicketActivityResponse])
def list_activity(
    ticket_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[TicketActivityResponse]:
    """List audit trail entries on a ticket."""
    items, total = ticket_service.list_activity(
        db,
        ticket_id=ticket_id,
        current_user=current_user,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[TicketActivityResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
