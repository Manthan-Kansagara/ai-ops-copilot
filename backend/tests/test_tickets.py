import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.cache import DashboardStatsCache
from app.models.document import DocumentVisibility
from app.models.ticket import ServiceTicket, TicketCategory, TicketPriority, TicketStatus
from app.models.user import User
from app.schemas.qa import LLMAnswerPayload
from app.schemas.ticket import TriageSuggestResponse
from app.services.ticket_service import get_dashboard_stats, sanitize_csv_cell
from tests.conftest import FakeEmbedder, FakeLLMClient
from tests.test_retrieval import seed_doc_with_chunk


def test_tickets_require_authentication(client: TestClient) -> None:
    ticket_id = uuid.uuid4()
    assert (
        client.post("/api/v1/tickets", json={"title": "VPN", "description": "down"}).status_code
        == 401
    )
    assert client.get("/api/v1/tickets").status_code == 401
    assert client.get(f"/api/v1/tickets/{ticket_id}").status_code == 401
    assert client.post("/api/v1/tickets/deflect", json={"query": "vpn error"}).status_code == 401
    assert client.get("/api/v1/tickets/dashboard-stats").status_code == 401
    assert client.get("/api/v1/tickets/export").status_code == 401


def test_ticket_lifecycle_sla_deadlines_and_owner_isolation(
    client: TestClient,
    standard_user: User,
    second_user: User,
    reviewer_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    owner_headers = auth_headers_for(standard_user)
    other_headers = auth_headers_for(second_user)
    staff_headers = auth_headers_for(reviewer_user)

    create_resp = client.post(
        "/api/v1/tickets",
        headers=owner_headers,
        json={
            "title": "Laptop cannot join Wi-Fi",
            "description": "Office Wi-Fi hangs after OS upgrade.",
            "category": "network",
            "priority": "urgent",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    ticket_id = created["id"]
    assert created["status"] == "open"
    assert created["is_overdue"] is False

    created_dt = datetime.fromisoformat(created["created_at"])
    due_dt = datetime.fromisoformat(created["due_at"])
    assert round((due_dt - created_dt).total_seconds()) == 4 * 3600

    # Another regular user receives 403 and does not see the ticket in their list.
    assert client.get(f"/api/v1/tickets/{ticket_id}", headers=other_headers).status_code == 403
    assert client.get("/api/v1/tickets", headers=other_headers).json()["total"] == 0

    # Standard user cannot transition open -> resolved directly or assign ticket.
    assert (
        client.patch(
            f"/api/v1/tickets/{ticket_id}",
            headers=owner_headers,
            json={"priority": "low"},
        ).status_code
        == 403
    )

    # Ops staff cannot skip open -> resolved (must move through in_progress first).
    invalid_transition = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        headers=staff_headers,
        json={"status": "resolved"},
    )
    assert invalid_transition.status_code == 409
    assert invalid_transition.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # Valid transition open -> in_progress + assign to reviewer.
    assign_resp = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        headers=staff_headers,
        json={"status": "in_progress", "assigned_to": str(reviewer_user.id)},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["status"] == "in_progress"
    assert assign_resp.json()["assigned_to"] == str(reviewer_user.id)

    # Search with q matches title.
    found = client.get("/api/v1/tickets?q=Wi-Fi", headers=staff_headers)
    assert found.status_code == 200
    assert found.json()["total"] == 1


def test_internal_notes_are_hidden_from_standard_users_in_comments_and_activity(
    client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    user_headers = auth_headers_for(standard_user)
    staff_headers = auth_headers_for(reviewer_user)

    ticket_id = client.post(
        "/api/v1/tickets",
        headers=user_headers,
        json={"title": "SSO error", "description": "ERR-5042 on login"},
    ).json()["id"]

    # Standard user cannot post internal notes.
    assert (
        client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            headers=user_headers,
            json={"body": "Attempt internal", "is_internal": True},
        ).status_code
        == 403
    )

    # Staff adds one internal note and one public reply.
    assert (
        client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            headers=staff_headers,
            json={"body": "Internal escalation to IAM team.", "is_internal": True},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/tickets/{ticket_id}/comments",
            headers=staff_headers,
            json={"body": "Please sync your device clock.", "is_internal": False},
        ).status_code
        == 201
    )

    user_comments = client.get(f"/api/v1/tickets/{ticket_id}/comments", headers=user_headers).json()
    assert user_comments["total"] == 1
    assert user_comments["items"][0]["body"] == "Please sync your device clock."

    staff_comments = client.get(
        f"/api/v1/tickets/{ticket_id}/comments", headers=staff_headers
    ).json()
    assert staff_comments["total"] == 2

    # Activity total count also omits internal-note events for standard users.
    user_activity = client.get(f"/api/v1/tickets/{ticket_id}/activity", headers=user_headers).json()
    staff_activity = client.get(
        f"/api/v1/tickets/{ticket_id}/activity", headers=staff_headers
    ).json()
    assert staff_activity["total"] == 3
    assert user_activity["total"] == 2


def test_overdue_filter_dashboard_stats_and_csv_formula_neutralization(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    reviewer_user: User,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    stale_created = datetime.now(UTC) - timedelta(hours=10)
    overdue_ticket = ServiceTicket(
        title="=CMD('calc')",
        description="Urgent SLA breached ticket.",
        category=TicketCategory.OTHER.value,
        priority=TicketPriority.URGENT.value,
        status=TicketStatus.OPEN.value,
        created_by=standard_user.id,
        created_at=stale_created,
        updated_at=stale_created,
    )
    db_session.add(overdue_ticket)
    db_session.commit()

    # Overdue queue filter surfaces the breached ticket.
    overdue_list = client.get(
        "/api/v1/tickets?overdue=true",
        headers=auth_headers_for(reviewer_user),
    ).json()
    assert overdue_list["total"] == 1
    assert overdue_list["items"][0]["is_overdue"] is True

    # Dashboard stats require reviewer/admin.
    assert (
        client.get(
            "/api/v1/tickets/dashboard-stats",
            headers=auth_headers_for(standard_user),
        ).status_code
        == 403
    )
    stats = client.get(
        "/api/v1/tickets/dashboard-stats",
        headers=auth_headers_for(reviewer_user),
    )
    assert stats.status_code == 200
    assert stats.json()["overdue_tickets"] == 1
    assert stats.json()["sla_compliance_rate"] == 0.0

    # Admin-only CSV export neutralizes dangerous spreadsheet prefixes.
    assert (
        client.get(
            "/api/v1/tickets/export",
            headers=auth_headers_for(reviewer_user),
        ).status_code
        == 403
    )
    csv_resp = client.get(
        "/api/v1/tickets/export",
        headers=auth_headers_for(admin_user),
    )
    assert csv_resp.status_code == 200
    assert "'=CMD('calc')" in csv_resp.text
    assert sanitize_csv_cell("+SUM(A1)") == "'+SUM(A1)"
    assert sanitize_csv_cell("@evil") == "'@evil"


def test_dashboard_stats_redis_cache_falls_back_cleanly_on_error(
    db_session: Session,
    standard_user: User,
) -> None:
    class _BrokenRedis:
        def get(self, _key: str) -> str:
            raise TimeoutError("redis down")

        def setex(self, _key: str, _ttl: int, _val: str) -> None:
            raise TimeoutError("redis down")

    db_session.add(
        ServiceTicket(
            title="Cache fallback check",
            description="Test DB fallback",
            category=TicketCategory.SOFTWARE.value,
            priority=TicketPriority.MEDIUM.value,
            status=TicketStatus.OPEN.value,
            created_by=standard_user.id,
        )
    )
    db_session.commit()

    cache = DashboardStatsCache(redis_client=_BrokenRedis(), ttl_seconds=30)
    stats = get_dashboard_stats(db_session, cache=cache)
    assert stats.total_tickets == 1


def test_ticket_deflection_uses_shared_docs_and_falls_back_when_ai_fails(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    second_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_embedder: FakeEmbedder,
    fake_llm_client: FakeLLMClient,
) -> None:
    query = "ERR-5042 SSO failure"
    vec = fake_embedder.embed_texts([query])[0]
    seed_doc_with_chunk(
        db_session,
        owner=second_user,
        title="Private Draft",
        content="Private ERR-5042 note.",
        embedding=vec,
        visibility=DocumentVisibility.PRIVATE,
    )
    seed_doc_with_chunk(
        db_session,
        owner=second_user,
        title="Incident Runbook",
        content="ERR-5042 indicates SSO token clock skew. Resync NTP clock.",
        embedding=vec,
        visibility=DocumentVisibility.SHARED,
    )

    fake_llm_client.canned_payload = LLMAnswerPayload(
        answer="Resync your OS clock via NTP to fix ERR-5042 [1].",
        used_sources=[1],
        can_answer=True,
    )
    ok = client.post(
        "/api/v1/tickets/deflect",
        headers=auth_headers_for(standard_user),
        json={"query": query, "include_answer": True},
    )
    assert ok.status_code == 200
    assert ok.json()["abstained"] is False
    assert [c["document_title"] for c in ok.json()["citations"]] == ["Incident Runbook"]

    # If AI fails during deflection, endpoint returns safe abstention fallback instead of blocking.
    fake_llm_client.fail_with = "provider down"
    fallback = client.post(
        "/api/v1/tickets/deflect",
        headers=auth_headers_for(standard_user),
        json={"query": query, "include_answer": True},
    )
    assert fallback.status_code == 200
    assert fallback.json()["abstained"] is True
    assert fallback.json()["citations"] == []


def test_triage_suggest_succeeds_and_returns_503_on_llm_error(
    client: TestClient,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    headers = auth_headers_for(standard_user)
    fake_llm_client.canned_payload = TriageSuggestResponse(
        category=TicketCategory.ACCESS,
        priority=TicketPriority.URGENT,
        summary="SSO login blocked by ERR-5042 token clock skew.",
    )
    ok = client.post(
        "/api/v1/tickets/triage",
        headers=headers,
        json={"title": "Cannot log in", "description": "Seeing ERR-5042 every attempt."},
    )
    assert ok.status_code == 200
    assert ok.json()["category"] == "access"
    assert ok.json()["priority"] == "urgent"

    fake_llm_client.fail_with = "timeout"
    down = client.post(
        "/api/v1/tickets/triage",
        headers=headers,
        json={"title": "Cannot log in", "description": "Seeing ERR-5042 every attempt."},
    )
    assert down.status_code == 503
    assert down.json()["error"]["code"] == "AI_UNAVAILABLE"
