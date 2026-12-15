import uuid
from datetime import datetime

from pydantic import BaseModel

from app.schemas.ticket import TicketDashboardStatsResponse


class EvalRunMetricResponse(BaseModel):
    id: uuid.UUID
    run_name: str
    retrieval_mode: str
    reranker_enabled: bool
    chunk_size_tokens: int
    chunk_overlap_tokens: int
    total_questions: int
    hit_rate_at_k: float
    mrr: float
    abstention_accuracy: float
    created_at: datetime


class AgentMetricsResponse(BaseModel):
    total_runs: int
    awaiting_approval: int
    completed: int
    rejected: int
    needs_manual_review: int
    by_state: dict[str, int]


class ObservabilityStatusResponse(BaseModel):
    langfuse_configured: bool
    langsmith_enabled: bool
    redis_configured: bool
    flashrank_enabled: bool
    mcp_mount_path: str
    mcp_tool_count: int


class AnalyticsOverviewResponse(BaseModel):
    tickets: TicketDashboardStatsResponse
    agent: AgentMetricsResponse
    eval_runs: list[EvalRunMetricResponse]
    observability: ObservabilityStatusResponse
