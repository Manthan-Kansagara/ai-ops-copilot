from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.eval_run import EvalRun
from app.models.ticket import ServiceTicket, TicketCategory, TicketPriority, TicketStatus
from app.models.user import User
from app.models.workflow import AgentRun, RunState


def test_analytics_overview_requires_admin(
    client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    assert client.get("/api/v1/analytics/overview").status_code == 401
    assert (
        client.get(
            "/api/v1/analytics/overview", headers=auth_headers_for(standard_user)
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/analytics/overview", headers=auth_headers_for(reviewer_user)
        ).status_code
        == 403
    )


def test_analytics_overview_aggregates_sla_agent_eval_and_safe_flags(
    client: TestClient,
    admin_user: User,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    db_session: Session,
) -> None:
    ticket = ServiceTicket(
        title="SSO clock skew",
        description="Users see ERR-5042 when signing in.",
        status=TicketStatus.OPEN.value,
        priority=TicketPriority.HIGH.value,
        category=TicketCategory.ACCESS.value,
        created_by=standard_user.id,
    )
    db_session.add(ticket)

    run = AgentRun(
        requester_id=standard_user.id,
        input_text="Issue SLA credit",
        state=RunState.AWAITING_APPROVAL.value,
        idempotency_key="analytics-run-1",
    )
    db_session.add(run)

    eval_row = EvalRun(
        run_name="Hybrid RRF (150)",
        retrieval_mode="hybrid",
        reranker_enabled=False,
        chunk_size_tokens=150,
        chunk_overlap_tokens=25,
        total_questions=45,
        hit_rate_at_k=1.0,
        mrr=1.0,
        abstention_accuracy=0.9778,
        details={"source": "internal_45_q"},
    )
    db_session.add(eval_row)
    db_session.commit()

    resp = client.get("/api/v1/analytics/overview", headers=auth_headers_for(admin_user))
    assert resp.status_code == 200
    body = resp.json()

    assert body["tickets"]["total_tickets"] >= 1
    assert body["agent"]["total_runs"] >= 1
    assert body["agent"]["awaiting_approval"] >= 1
    assert any(item["run_name"] == "Hybrid RRF (150)" for item in body["eval_runs"])
    assert body["observability"]["mcp_mount_path"] == "/mcp"
    assert body["observability"]["mcp_tool_count"] == 5
    assert "api_key" not in body["observability"]
    assert "secret" not in str(body["observability"]).lower()
