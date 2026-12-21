"""Regression tests: MCP authentication, approval binding and single use."""

import json
import threading
import uuid
from collections.abc import Callable, Generator
from datetime import timedelta
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.main import create_app
from app.models.ticket import (
    ServiceTicket,
    TicketActivity,
    TicketCategory,
    TicketComment,
    TicketPriority,
    TicketStatus,
)
from app.models.user import User, UserRole
from app.models.workflow import (
    AgentApproval,
    AgentExecution,
    AgentRun,
    ApprovalDecision,
    RunState,
)
from app.services.mcp_execution_service import post_approved_reply
from tests.conftest import create_user

REPLY = "Your access has been restored."
Headers = Callable[[User], dict[str, str]]


@pytest.fixture
def mcp_client(db_session: Session, test_settings: Settings) -> Generator[TestClient, None, None]:
    factory = sessionmaker(
        bind=db_session.connection(),
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    with TestClient(create_app(test_settings, mcp_session_factory=factory)) as client:
        yield client


def rpc(client: TestClient, method: str, params: dict[str, Any], headers: dict[str, str]) -> Any:
    return client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        headers={"Accept": "application/json, text/event-stream", **headers},
    )


def post_reply(
    client: TestClient,
    headers: dict[str, str],
    run_id: uuid.UUID,
    ticket_id: uuid.UUID,
    body: str = REPLY,
) -> dict[str, Any]:
    arguments = {"ticket_id": str(ticket_id), "body": body, "approval_reference": str(run_id)}
    response = rpc(
        client, "tools/call", {"name": "post_public_ticket_reply", "arguments": arguments}, headers
    )
    assert response.status_code == 200
    result = response.json()["result"]
    payload = result.get("structuredContent") or json.loads(result["content"][0]["text"])
    return payload.get("result", payload)


def make_ticket(db: Session, owner: User) -> ServiceTicket:
    ticket = ServiceTicket(
        title="MCP security",
        description="Reply target.",
        category=TicketCategory.ACCESS.value,
        priority=TicketPriority.HIGH.value,
        status=TicketStatus.OPEN.value,
        created_by=owner.id,
    )
    db.add(ticket)
    db.commit()
    return ticket


def make_approved_run(db: Session, owner: User, reviewer: User, ticket: ServiceTicket) -> AgentRun:
    action = {
        "action_type": "send_reply_draft",
        "arguments": {"request_id": str(ticket.id), "text": REPLY},
    }
    run = AgentRun(
        requester_id=owner.id,
        ticket_id=ticket.id,
        input_text="Reply via MCP",
        state=RunState.APPROVED.value,
        final_action=action,
        idempotency_key=f"mcp-{uuid.uuid4()}",
    )
    db.add(run)
    db.flush()
    db.add(
        AgentApproval(
            run_id=run.id, reviewer_id=reviewer.id, decision=ApprovalDecision.APPROVED.value
        )
    )
    db.commit()
    return run


def comment_count(db: Session, *tickets: ServiceTicket) -> int:
    ids = [t.id for t in tickets]
    stmt = select(func.count()).select_from(TicketComment).where(TicketComment.ticket_id.in_(ids))
    return db.scalar(stmt) or 0


@pytest.mark.parametrize("method", ["initialize", "tools/list", "tools/call"])
def test_anonymous_access_is_rejected(mcp_client: TestClient, method: str) -> None:
    response = rpc(mcp_client, method, {"name": "list_service_tickets", "arguments": {}}, {})
    assert response.status_code == 401
    assert "items" not in response.text


def test_staff_token_can_list_tools(
    mcp_client: TestClient, reviewer_user: User, auth_headers_for: Headers
) -> None:
    response = rpc(mcp_client, "tools/list", {}, auth_headers_for(reviewer_user))
    assert response.status_code == 200
    assert "get_platform_health" in response.text


def test_invalid_forged_and_expired_tokens_are_rejected(
    mcp_client: TestClient, admin_user: User, test_settings: Settings
) -> None:
    claims = {"sub": str(admin_user.id), "role": "admin", "exp": utc_now() + timedelta(minutes=5)}
    forged = jwt.encode(claims, "x" * 40, algorithm="HS256")
    expired = jwt.encode(
        {**claims, "exp": utc_now() - timedelta(minutes=5)},
        test_settings.jwt_secret,
        algorithm="HS256",
    )
    for token in ("garbage", forged, expired):
        response = rpc(mcp_client, "tools/list", {}, {"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


def test_standard_and_inactive_users_are_forbidden(
    db_session: Session,
    mcp_client: TestClient,
    standard_user: User,
    auth_headers_for: Headers,
) -> None:
    inactive = create_user(
        db_session, email="gone@example.com", full_name="Gone", role=UserRole.ADMIN, is_active=False
    )
    for user in (standard_user, inactive):
        response = rpc(mcp_client, "tools/list", {}, auth_headers_for(user))
        assert response.status_code == 403


def test_other_reviewer_cannot_execute_someone_elses_approval(
    db_session: Session,
    mcp_client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Headers,
) -> None:
    other = create_user(
        db_session, email="other@example.com", full_name="Other", role=UserRole.REVIEWER
    )
    ticket = make_ticket(db_session, standard_user)
    run = make_approved_run(db_session, standard_user, reviewer_user, ticket)

    result = post_reply(mcp_client, auth_headers_for(other), run.id, ticket.id)

    assert result["error"]["code"] == "FORBIDDEN"
    assert comment_count(db_session, ticket) == 0


@pytest.mark.parametrize("caller", ["reviewer_user", "admin_user"])
def test_authorized_execution_succeeds_and_cannot_be_reused(
    db_session: Session,
    mcp_client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Headers,
    request: pytest.FixtureRequest,
    caller: str,
) -> None:
    ticket = make_ticket(db_session, standard_user)
    run = make_approved_run(db_session, standard_user, reviewer_user, ticket)
    headers = auth_headers_for(request.getfixturevalue(caller))

    first = post_reply(mcp_client, headers, run.id, ticket.id)
    second = post_reply(mcp_client, headers, run.id, ticket.id)

    assert first["ok"] is True, first
    assert second["error"]["code"] == "APPROVAL_ALREADY_USED"
    assert comment_count(db_session, ticket) == 1
    db_session.expire_all()
    assert db_session.get(AgentRun, run.id).state == RunState.COMPLETED.value  # type: ignore[union-attr]


@pytest.mark.parametrize("body", ["Something else entirely.", REPLY + " ", REPLY.upper()])
def test_different_reply_text_is_rejected(
    db_session: Session,
    mcp_client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Headers,
    body: str,
) -> None:
    ticket = make_ticket(db_session, standard_user)
    run = make_approved_run(db_session, standard_user, reviewer_user, ticket)

    result = post_reply(mcp_client, auth_headers_for(reviewer_user), run.id, ticket.id, body)

    assert result["error"]["code"] == "APPROVAL_MISMATCH"
    assert comment_count(db_session, ticket) == 0


def test_another_ticket_is_rejected(
    db_session: Session,
    mcp_client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Headers,
) -> None:
    approved, other = make_ticket(db_session, standard_user), make_ticket(db_session, standard_user)
    run = make_approved_run(db_session, standard_user, reviewer_user, approved)

    result = post_reply(mcp_client, auth_headers_for(reviewer_user), run.id, other.id)

    assert result["error"]["code"] == "APPROVAL_MISMATCH"
    assert comment_count(db_session, approved, other) == 0


def test_unapproved_and_completed_runs_are_rejected(
    db_session: Session,
    mcp_client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Headers,
) -> None:
    ticket = make_ticket(db_session, standard_user)
    headers = auth_headers_for(reviewer_user)
    missing = post_reply(mcp_client, headers, uuid.uuid4(), ticket.id)
    run = make_approved_run(db_session, standard_user, reviewer_user, ticket)
    run.state = RunState.COMPLETED.value
    db_session.commit()
    finished = post_reply(mcp_client, headers, run.id, ticket.id)

    assert missing["error"]["code"] == "APPROVAL_REQUIRED"
    assert finished["error"]["code"] == "RUN_NOT_EXECUTABLE"
    assert comment_count(db_session, ticket) == 0


@pytest.mark.parametrize("rival", ["second_mcp_call", "execution_elsewhere"])
def test_concurrent_consumption(test_engine: Engine, rival: str) -> None:
    """Separate connections, real commits.

    second_mcp_call: two callers race and exactly one posts.
    execution_elsewhere: another transaction completes the run while the caller
    waits. Only a row lock taken before the state check makes the caller see it.
    """
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    tag = uuid.uuid4().hex[:8]
    with factory() as db:
        owner = create_user(db, email=f"o-{tag}@example.com", full_name="Owner")
        reviewer = create_user(
            db, email=f"r-{tag}@example.com", full_name="Rev", role=UserRole.REVIEWER
        )
        ticket = make_ticket(db, owner)
        run = make_approved_run(db, owner, reviewer, ticket)

    outcomes: list[str] = []

    def consume() -> None:
        with factory() as db:
            try:
                post_approved_reply(
                    db, run_id=run.id, ticket_id=ticket.id, body=REPLY, actor=reviewer
                )
                outcomes.append("posted")
            except AppError as exc:
                db.rollback()
                outcomes.append(exc.code)

    try:
        count = 2 if rival == "second_mcp_call" else 1
        threads = [threading.Thread(target=consume) for _ in range(count)]
        with factory() as blocker:
            locked = blocker.scalar(select(AgentRun).where(AgentRun.id == run.id).with_for_update())
            assert locked is not None
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=1.0)
            assert all(t.is_alive() for t in threads), f"did not wait: {outcomes}"
            if rival == "execution_elsewhere":
                locked.state = RunState.COMPLETED.value
                blocker.commit()
            else:
                blocker.rollback()
        for thread in threads:
            thread.join(timeout=20)

        expected = (
            ["APPROVAL_ALREADY_USED", "posted"]
            if rival == "second_mcp_call"
            else ["RUN_NOT_EXECUTABLE"]
        )
        assert sorted(outcomes) == expected
        with factory() as db:
            assert comment_count(db, ticket) == (1 if rival == "second_mcp_call" else 0)
    finally:
        with factory() as db:
            db.execute(delete(AgentExecution).where(AgentExecution.run_id == run.id))
            db.execute(delete(AgentRun).where(AgentRun.id == run.id))
            db.execute(delete(TicketActivity).where(TicketActivity.ticket_id == ticket.id))
            db.execute(delete(TicketComment).where(TicketComment.ticket_id == ticket.id))
            db.execute(delete(ServiceTicket).where(ServiceTicket.id == ticket.id))
            db.execute(delete(User).where(User.id.in_([owner.id, reviewer.id])))
            db.commit()
