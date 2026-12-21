import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.mcp.server import create_mcp_server
from app.models.ticket import ServiceTicket, TicketCategory, TicketPriority, TicketStatus
from app.models.user import User
from app.models.workflow import AgentRun, RunState
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from tests.conftest import FakeLLMClient


def test_pagination_rejects_limit_above_100_across_list_endpoints(
    client: TestClient,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    headers = auth_headers_for(admin_user)
    assert client.get("/api/v1/tickets?limit=101", headers=headers).status_code == 422
    assert client.get("/api/v1/documents?limit=101", headers=headers).status_code == 422
    assert client.get("/api/v1/runs?limit=101", headers=headers).status_code == 422


def test_json_body_size_guard_rejects_oversized_payload_with_413(
    client: TestClient,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    headers = auth_headers_for(standard_user)
    oversized = {"title": "Too big", "description": "a" * 70_000}
    resp = client.post("/api/v1/tickets", headers=headers, json=oversized)
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "CONTENT_TOO_LARGE"


def test_ticket_invalid_status_jump_and_invalid_assignee_rejected(
    client: TestClient,
    standard_user: User,
    second_user: User,
    reviewer_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    user_headers = auth_headers_for(standard_user)
    staff_headers = auth_headers_for(reviewer_user)

    create_resp = client.post(
        "/api/v1/tickets",
        headers=user_headers,
        json={"title": "Printer offline", "description": "Floor 2 printer unreachable"},
    )
    assert create_resp.status_code == 201
    ticket_id = create_resp.json()["id"]

    # Illegal shortcut open -> resolved must fail with 409.
    jump_resp = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        headers=staff_headers,
        json={"status": "resolved"},
    )
    assert jump_resp.status_code == 409

    # Assigning a ticket to a non-staff standard user must fail with 422.
    assign_resp = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        headers=staff_headers,
        json={"assigned_to": str(second_user.id)},
    )
    assert assign_resp.status_code == 422

    # Standard requester cannot post internal staff notes.
    internal_resp = client.post(
        f"/api/v1/tickets/{ticket_id}/comments",
        headers=user_headers,
        json={"body": "Trying internal note", "is_internal": True},
    )
    assert internal_resp.status_code == 403


def test_missing_ticket_subroutes_return_404(
    client: TestClient,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    headers = auth_headers_for(admin_user)
    missing_id = uuid.uuid4()
    assert client.get(f"/api/v1/tickets/{missing_id}/comments", headers=headers).status_code == 404
    assert client.get(f"/api/v1/tickets/{missing_id}/activity", headers=headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/tickets/{missing_id}", headers=headers, json={"status": "in_progress"}
        ).status_code
        == 404
    )


def test_agent_idempotency_key_replay_returns_existing_run_with_200(
    client: TestClient,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    fake_llm_client.queue_responses(
        ClassificationOutput(
            category=RequestCategory.BILLING,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.88,
            rationale="Valid billing request",
        ),
        GatheringPlanOutput(tool_calls=[], reasoning="No extra tool lookups needed."),
        RawProposedActionOutput(
            action_type="create_ticket",
            arguments={"summary": "Follow up invoice", "priority": "medium"},
            rationale="Create billing ticket.",
            evidence_used=[],
        ),
    )

    headers = {**auth_headers_for(standard_user), "Idempotency-Key": "idem-replay-xyz"}
    first = client.post("/api/v1/runs", headers=headers, json={"input_text": "Invoice duplicate"})
    assert first.status_code == 201

    replay = client.post("/api/v1/runs", headers=headers, json={"input_text": "Invoice duplicate"})
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]


def test_agent_rejects_credit_above_max_cap_and_blocks_double_decision(
    client: TestClient,
    standard_user: User,
    reviewer_user: User,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    fake_llm_client.queue_responses(
        ClassificationOutput(
            category=RequestCategory.BILLING,
            urgency=RequestUrgency.HIGH,
            confidence=0.9,
            rationale="Valid billing refund",
        ),
        GatheringPlanOutput(tool_calls=[], reasoning="No extra tool lookups needed."),
        RawProposedActionOutput(
            action_type="issue_credit",
            arguments={"customer_id": "C-101", "amount": 50.0},
            rationale="Small goodwill credit.",
            evidence_used=[],
        ),
    )
    run_resp = client.post(
        "/api/v1/runs",
        headers={**auth_headers_for(standard_user), "Idempotency-Key": "idem-credit-cap"},
        json={"input_text": "Please refund $50"},
    )
    assert run_resp.status_code == 201
    run_id = run_resp.json()["id"]

    # Edited amount > MAX_CREDIT_AMOUNT ($500) must fail validation (422).
    too_big = client.post(
        f"/api/v1/runs/{run_id}/approve",
        headers=auth_headers_for(admin_user),
        json={
            "edited_action": {
                "action_type": "issue_credit",
                "arguments": {"customer_id": "C-101", "amount": 900.0},
            }
        },
    )
    assert too_big.status_code == 422

    # Reviewer rejects the run -> subsequent approve must fail with 409 ALREADY_DECIDED.
    reject_resp = client.post(
        f"/api/v1/runs/{run_id}/reject",
        headers=auth_headers_for(reviewer_user),
        json={"comment": "Not eligible"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["state"] == RunState.REJECTED.value

    second_decision = client.post(
        f"/api/v1/runs/{run_id}/approve",
        headers=auth_headers_for(admin_user),
        json={"comment": "Late approve"},
    )
    assert second_decision.status_code == 409
    assert second_decision.json()["error"]["code"] == "ALREADY_DECIDED"


def test_mcp_tool_validation_and_unknown_ticket_return_structured_errors(
    db_session: Session,
    standard_user: User,
    test_settings: Settings,
) -> None:
    mcp = create_mcp_server(settings=test_settings, session_factory=lambda: db_session)
    tools = {tool.name: tool.fn for tool in mcp._tool_manager.list_tools()}

    short_query = tools["search_shared_knowledge"](query="a")
    assert short_query["ok"] is False
    assert short_query["error"]["status_code"] == 422

    bad_uuid = tools["get_ticket_public_details"](ticket_id="not-a-uuid")
    assert bad_uuid["ok"] is False
    assert bad_uuid["error"]["status_code"] == 422

    missing_ticket = tools["get_ticket_public_details"](ticket_id=str(uuid.uuid4()))
    assert missing_ticket["ok"] is False
    assert missing_ticket["error"]["status_code"] == 404

    run = AgentRun(
        requester_id=standard_user.id,
        input_text="Check ticket",
        state=RunState.AWAITING_APPROVAL.value,
        idempotency_key="mcp-edge-1",
    )
    ticket = ServiceTicket(
        title="Edge ticket",
        description="desc",
        status=TicketStatus.OPEN.value,
        priority=TicketPriority.LOW.value,
        category=TicketCategory.OTHER.value,
        created_by=standard_user.id,
    )
    db_session.add_all([run, ticket])
    db_session.commit()

    bad_ref = tools["post_public_ticket_reply"](
        ticket_id=str(ticket.id), body="Hello", approval_reference="not-a-uuid", ctx=None
    )
    assert bad_ref["ok"] is False
    assert bad_ref["error"]["status_code"] == 403


def test_security_headers_attached_to_responses(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
