import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    get_embedder,
    get_llm_client,
    get_session_factory,
    require_reviewer,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import get_db
from app.llm.base import LLMClient
from app.llm.embeddings import Embedder
from app.models.user import User
from app.models.workflow import RunState
from app.schemas.audit import AuditLogResponse
from app.schemas.common import PaginatedResponse
from app.schemas.run import (
    ApprovalResponse,
    ApproveRunRequest,
    CreateRunRequest,
    ExecutionResponse,
    RejectRunRequest,
    RunDetailResponse,
    RunSummaryResponse,
    ToolCallResponse,
)
from app.services import audit_service, workflow_service
from app.tools.registry import build_default_registry

router = APIRouter(prefix="/runs", tags=["runs"])

_initial_settings = get_settings()
run_rate_limiter = SlidingWindowRateLimiter(
    max_requests=_initial_settings.run_rate_limit_max_requests,
    window_seconds=_initial_settings.run_rate_limit_window_seconds,
    redis_url=_initial_settings.redis_url,
)


def enforce_run_rate_limit(current_user: Annotated[User, Depends(get_current_user)]) -> None:
    """Rate-limit workflow run creation per authenticated user."""
    run_rate_limiter.check(f"runs:{current_user.id}")


@router.post(
    "",
    response_model=RunSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_run_rate_limit)],
)
def create_run(
    payload: CreateRunRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> RunSummaryResponse:
    """Submit a request or ticket to the LangGraph workflow and pause for HITL approval."""
    if idempotency_key is None:
        raise AppError(
            status_code=422,
            code="MISSING_IDEMPOTENCY_KEY",
            message="Idempotency-Key header is required.",
        )

    run, created = workflow_service.create_or_get_run(
        db,
        requester=current_user,
        input_text=payload.input_text,
        idempotency_key=idempotency_key,
        ticket_id=payload.ticket_id,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
        if run.state not in workflow_service.INCOMPLETE_PRE_APPROVAL_STATES:
            return RunSummaryResponse.model_validate(run)

    registry = build_default_registry(
        settings,
        db=db,
        actor=current_user,
        embedder=embedder,
        llm_client=llm_client,
    )
    advanced = workflow_service.advance_run(
        run.id,
        db=db,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )
    return RunSummaryResponse.model_validate(advanced)


@router.get("", response_model=PaginatedResponse[RunSummaryResponse])
def list_runs(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    state: Annotated[RunState | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[RunSummaryResponse]:
    """List workflow runs scoped by user role."""
    items, total = workflow_service.list_runs(
        db,
        current_user=current_user,
        state=state,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[RunSummaryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{run_id}", response_model=RunDetailResponse)
def get_run(
    run_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RunDetailResponse:
    """Return full workflow run details including tool calls, approval, and execution."""
    run, tool_calls, approval, execution = workflow_service.get_run_with_related(
        db,
        run_id=run_id,
        current_user=current_user,
    )
    summary = RunSummaryResponse.model_validate(run)
    return RunDetailResponse(
        **summary.model_dump(),
        gathered_context=run.gathered_context,
        tool_calls=[ToolCallResponse.model_validate(tc) for tc in tool_calls],
        approval=ApprovalResponse.model_validate(approval) if approval is not None else None,
        execution=ExecutionResponse.model_validate(execution) if execution is not None else None,
    )


@router.post("/{run_id}/approve", response_model=RunSummaryResponse)
def approve_run(
    run_id: uuid.UUID,
    payload: ApproveRunRequest,
    reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
) -> RunSummaryResponse:
    """Approve (optionally editing) a paused workflow run and execute its approved action."""
    registry = build_default_registry(
        settings,
        db=db,
        actor=reviewer,
        embedder=embedder,
        llm_client=llm_client,
    )
    updated = workflow_service.decide_and_resume_run(
        db,
        run_id=run_id,
        reviewer=reviewer,
        action="approve",
        settings=settings,
        llm_client=llm_client,
        registry=registry,
        approve_payload=payload,
    )
    return RunSummaryResponse.model_validate(updated)


@router.post("/{run_id}/reject", response_model=RunSummaryResponse)
def reject_run(
    run_id: uuid.UUID,
    payload: RejectRunRequest,
    reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
) -> RunSummaryResponse:
    """Reject a paused workflow run without executing any side effects."""
    updated = workflow_service.decide_and_resume_run(
        db,
        run_id=run_id,
        reviewer=reviewer,
        action="reject",
        settings=settings,
        llm_client=llm_client,
        reject_payload=payload,
    )
    return RunSummaryResponse.model_validate(updated)


@router.post("/{run_id}/retry", response_model=RunSummaryResponse)
def retry_run(
    run_id: uuid.UUID,
    reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
) -> RunSummaryResponse:
    """Retry a failed workflow run safely without duplicating already-completed steps."""
    registry = build_default_registry(
        settings,
        db=db,
        actor=reviewer,
        embedder=embedder,
        llm_client=llm_client,
    )
    updated = workflow_service.retry_run(
        db,
        run_id=run_id,
        actor=reviewer,
        settings=settings,
        llm_client=llm_client,
        registry=registry,
    )
    return RunSummaryResponse.model_validate(updated)


@router.get("/{run_id}/audit", response_model=PaginatedResponse[AuditLogResponse])
def list_run_audit(
    run_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    session_factory: Annotated[Callable[[], Session], Depends(get_session_factory)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[AuditLogResponse]:
    """List chronological audit log events for one workflow run."""
    _ = request, session_factory
    items, total = audit_service.list_run_audit(
        db,
        run_id=run_id,
        current_user=current_user,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
