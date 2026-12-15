import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_reviewer
from app.db.session import get_db
from app.models.user import User
from app.schemas.audit import AuditLogResponse
from app.schemas.common import PaginatedResponse
from app.services import audit_service

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=PaginatedResponse[AuditLogResponse])
def list_audit_events(
    _reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    event: Annotated[str | None, Query(max_length=64)] = None,
    run_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[AuditLogResponse]:
    """List global append-only audit log entries for reviewers and administrators."""
    items, total = audit_service.list_global_audit(
        db,
        event=event,
        run_id=run_id,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
