import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.ticket import (
    TicketActivityAction,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)


class TicketSort(StrEnum):
    CREATED_AT_DESC = "created_at_desc"
    CREATED_AT_ASC = "created_at_asc"
    UPDATED_AT_DESC = "updated_at_desc"
    PRIORITY_DESC = "priority_desc"


class TicketCreate(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=1, max_length=5000)
    category: TicketCategory = TicketCategory.OTHER
    priority: TicketPriority = TicketPriority.MEDIUM

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class TicketUpdate(BaseModel):
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: TicketCategory | None = None
    assigned_to: uuid.UUID | None = None


class TicketResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    created_by: uuid.UUID
    assigned_to: uuid.UUID | None
    resolved_at: datetime | None
    due_at: datetime
    is_overdue: bool
    created_at: datetime
    updated_at: datetime


class TicketCommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    is_internal: bool = False

    @field_validator("body")
    @classmethod
    def strip_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment body cannot be blank.")
        return cleaned


class TicketCommentAuthor(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    role: str


class TicketCommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID
    author_id: uuid.UUID
    author: TicketCommentAuthor
    body: str
    is_internal: bool
    created_at: datetime
    updated_at: datetime


class TicketActivityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ticket_id: uuid.UUID
    actor_id: uuid.UUID
    actor: TicketCommentAuthor
    action: TicketActivityAction
    details: dict[str, Any]
    created_at: datetime


class TriageSuggestRequest(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=1, max_length=5000)


class TriageSuggestResponse(BaseModel):
    category: TicketCategory
    priority: TicketPriority
    summary: str = Field(min_length=1, max_length=240)


class DailyTicketCount(BaseModel):
    date: date
    count: int


class TicketDashboardStatsResponse(BaseModel):
    total_tickets: int
    overdue_tickets: int
    sla_compliance_rate: float
    avg_resolution_hours: float | None
    by_status: dict[str, int]
    by_priority: dict[str, int]
    by_category: dict[str, int]
    created_last_14_days: list[DailyTicketCount]
