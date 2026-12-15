from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.cache import DashboardStatsCache
from app.core.config import Settings
from app.models.eval_run import EvalRun
from app.models.workflow import AgentRun, RunState
from app.schemas.analytics import (
    AgentMetricsResponse,
    AnalyticsOverviewResponse,
    EvalRunMetricResponse,
    ObservabilityStatusResponse,
)
from app.services import ticket_service


def get_analytics_overview(
    db: Session,
    *,
    cache: DashboardStatsCache,
    settings: Settings,
) -> AnalyticsOverviewResponse:
    """Aggregate SLA stats, LangGraph run counts, RAG eval runs, and safe telemetry flags."""
    ticket_stats = ticket_service.get_dashboard_stats(db, cache=cache)

    rows = db.execute(
        select(AgentRun.state, func.count(AgentRun.id)).group_by(AgentRun.state)
    ).all()
    by_state: dict[str, int] = {state: int(count) for state, count in rows}
    total_runs = sum(by_state.values())

    agent_metrics = AgentMetricsResponse(
        total_runs=total_runs,
        awaiting_approval=by_state.get(RunState.AWAITING_APPROVAL.value, 0),
        completed=by_state.get(RunState.COMPLETED.value, 0),
        rejected=by_state.get(RunState.REJECTED.value, 0),
        needs_manual_review=by_state.get(RunState.NEEDS_MANUAL_REVIEW.value, 0),
        by_state=by_state,
    )

    eval_rows = list(db.scalars(select(EvalRun).order_by(EvalRun.created_at.asc()).limit(20)))
    eval_metrics = [
        EvalRunMetricResponse(
            id=row.id,
            run_name=row.run_name,
            retrieval_mode=row.retrieval_mode,
            reranker_enabled=row.reranker_enabled,
            chunk_size_tokens=row.chunk_size_tokens,
            chunk_overlap_tokens=row.chunk_overlap_tokens,
            total_questions=row.total_questions,
            hit_rate_at_k=row.hit_rate_at_k,
            mrr=row.mrr,
            abstention_accuracy=row.abstention_accuracy,
            created_at=row.created_at,
        )
        for row in eval_rows
    ]

    observability = ObservabilityStatusResponse(
        langfuse_configured=bool(
            settings.langfuse_enabled
            and settings.langfuse_public_key
            and settings.langfuse_secret_key
        ),
        langsmith_enabled=bool(settings.langchain_tracing_v2 and settings.langsmith_api_key),
        redis_configured=bool(settings.redis_url.strip()),
        flashrank_enabled=settings.reranker_enabled,
        mcp_mount_path="/mcp",
        mcp_tool_count=5,
    )

    return AnalyticsOverviewResponse(
        tickets=ticket_stats,
        agent=agent_metrics,
        eval_runs=eval_metrics,
        observability=observability,
    )
