from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.mcp.server import create_mcp_server
from app.models.document import DocumentVisibility
from app.models.ticket import (
    ServiceTicket,
    TicketCategory,
    TicketComment,
    TicketPriority,
    TicketStatus,
)
from app.models.user import User
from app.models.workflow import AgentApproval, AgentRun, ApprovalDecision, RunState
from tests.conftest import FakeEmbedder
from tests.test_retrieval import seed_doc_with_chunk


def _session_factory_for(db_session: Session) -> Callable[[], Session]:
    return sessionmaker(
        bind=db_session.connection(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )


def test_mcp_read_tools_enforce_shared_kb_and_hide_internal_notes(
    db_session: Session,
    standard_user: User,
    admin_user: User,
    test_settings: Settings,
    fake_embedder: FakeEmbedder,
) -> None:
    seed_doc_with_chunk(
        db_session,
        owner=standard_user,
        title="Private Notes",
        content="Confidential private token keyword secretxyz.",
        embedding=fake_embedder.embed_texts(["secretxyz"])[0],
        visibility=DocumentVisibility.PRIVATE,
    )
    seed_doc_with_chunk(
        db_session,
        owner=admin_user,
        title="Shared Runbook",
        content="Shared troubleshooting guide for secretxyz clock skew.",
        embedding=fake_embedder.embed_texts(["secretxyz"])[0],
        visibility=DocumentVisibility.SHARED,
    )

    ticket = ServiceTicket(
        title="Ticket for MCP inspection",
        description="Needs public comment privacy.",
        category=TicketCategory.ACCESS.value,
        priority=TicketPriority.HIGH.value,
        status=TicketStatus.OPEN.value,
        created_by=standard_user.id,
    )
    db_session.add(ticket)
    db_session.flush()
    db_session.add_all(
        [
            TicketComment(
                ticket_id=ticket.id,
                author_id=admin_user.id,
                body="Internal admin note — never expose over MCP.",
                is_internal=True,
            ),
            TicketComment(
                ticket_id=ticket.id,
                author_id=standard_user.id,
                body="Public user reply visible over MCP.",
                is_internal=False,
            ),
        ]
    )
    db_session.commit()

    mcp = create_mcp_server(
        settings=test_settings,
        session_factory=_session_factory_for(db_session),
    )

    # Search returns ONLY shared document chunks.
    kb_res = mcp._tool_manager._tools["search_shared_knowledge"].fn(query="secretxyz", limit=5)  # type: ignore[attr-defined]
    assert kb_res["ok"] is True
    assert [item["document_title"] for item in kb_res["results"]] == ["Shared Runbook"]

    # Ticket detail exposes ONLY non-internal comments.
    tkt_res = mcp._tool_manager._tools["get_ticket_public_details"].fn(ticket_id=str(ticket.id))  # type: ignore[attr-defined]
    assert tkt_res["ok"] is True
    bodies = [c["body"] for c in tkt_res["ticket"]["public_comments"]]
    assert bodies == ["Public user reply visible over MCP."]


def test_mcp_write_tool_rejects_unapproved_reference_and_posts_when_approved(
    db_session: Session,
    standard_user: User,
    reviewer_user: User,
    test_settings: Settings,
) -> None:
    ticket = ServiceTicket(
        title="MCP reply approval test",
        description="Requires approval_reference.",
        category=TicketCategory.SOFTWARE.value,
        priority=TicketPriority.MEDIUM.value,
        status=TicketStatus.OPEN.value,
        created_by=standard_user.id,
    )
    db_session.add(ticket)
    db_session.flush()

    run = AgentRun(
        requester_id=standard_user.id,
        ticket_id=ticket.id,
        input_text="Reply via MCP",
        state=RunState.APPROVED.value,
        idempotency_key="mcp-write-test-1",
    )
    db_session.add(run)
    db_session.flush()

    mcp = create_mcp_server(
        settings=test_settings,
        session_factory=_session_factory_for(db_session),
    )
    write_fn = mcp._tool_manager._tools["post_public_ticket_reply"].fn  # type: ignore[attr-defined]

    # Invalid / unapproved references are rejected with 403 APPROVAL_REQUIRED.
    bad_ref = write_fn(ticket_id=str(ticket.id), body="Hello", approval_reference="not-a-uuid")
    assert bad_ref["ok"] is False
    assert bad_ref["error"]["status_code"] == 403

    unapproved_ref = write_fn(
        ticket_id=str(ticket.id), body="Hello", approval_reference=str(run.id)
    )
    assert unapproved_ref["ok"] is False
    assert unapproved_ref["error"]["status_code"] == 403

    # Once approved in DB, MCP write tool posts the public comment.
    db_session.add(
        AgentApproval(
            run_id=run.id,
            reviewer_id=reviewer_user.id,
            decision=ApprovalDecision.APPROVED.value,
        )
    )
    db_session.commit()

    ok = write_fn(
        ticket_id=str(ticket.id), body="Approved MCP reply.", approval_reference=str(run.id)
    )
    assert ok["ok"] is True
    assert ok["comment"]["is_internal"] is False
    stored = list(
        db_session.scalars(select(TicketComment).where(TicketComment.ticket_id == ticket.id))
    )
    assert len(stored) == 1
    assert stored[0].body == "Approved MCP reply."


def test_mounted_mcp_endpoint_rejects_uninitialized_get_with_streamable_http(
    client: TestClient,
) -> None:
    # Ensures FastMCP ASGI mount + session manager initialized inside FastAPI lifespan.
    resp = client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={"Accept": "application/json, text/event-stream"},
    )
    assert resp.status_code == 200
    assert "get_platform_health" in resp.text
