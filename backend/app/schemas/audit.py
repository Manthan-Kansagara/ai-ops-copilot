import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.workflow import AuditActorType


class AuditLogResponse(BaseModel):
    """Public representation of an append-only workflow audit entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    actor_type: AuditActorType
    actor_id: uuid.UUID | None
    event: str
    details: dict[str, Any]
    created_at: datetime
