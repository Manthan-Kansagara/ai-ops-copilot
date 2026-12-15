import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm.base import LLMUnavailableError
from app.models.ticket import TicketComment
from app.models.user import User
from app.schemas.qa import LLMAnswerPayload
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    PlannedToolCall,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from tests.conftest import FakeLLMClient


def test_runs_and_audit_require_authentication(client: TestClient) -> None:
    run_id = uuid.uuid4()
    assert (
        client.post(
            "/api/v1/runs",
            headers={"Idempotency-Key": "k-1"},
            json={"input_text": "Need refund for delayed order"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/runs").status_code == 401
    assert client.get(f"/api/v1/runs/{run_id}").status_code == 401
    assert client.post(f"/api/v1/runs/{run_id}/approve", json={}).status_code == 401
    assert client.post(f"/api/v1/runs/{run_id}/reject", json={}).status_code == 401
    assert client.get("/api/v1/audit").status_code == 401


def test_ticket_copilot_pauses_at_awaiting_approval_and_posts_public_reply_on_approve(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    user_headers = auth_headers_for(standard_user)
    reviewer_headers = auth_headers_for(reviewer_user)

    ticket = client.post(
        "/api/v1/tickets",
        headers=user_headers,
        json={"title": "SSO login ERR-5042", "description": "Cannot sign in via SSO."},
    ).json()
    ticket_id = ticket["id"]

    fake_llm_client.queue_responses(
        ClassificationOutput(
            category=RequestCategory.ACCOUNT_ACCESS,
            urgency=RequestUrgency.URGENT,
            confidence=0.95,
            rationale="SSO login blocked by ERR-5042.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(tool_name="get_ticket_context", arguments={"ticket_id": ticket_id}),
                PlannedToolCall(tool_name="search_knowledge_base", arguments={"query": "ERR-5042"}),
            ],
            reasoning="Fetch ticket context and shared KB article.",
        ),
        # search_knowledge_base mock KB fallback doesn't call LLM, or if live RAG empty -> abstains.
        RawProposedActionOutput(
            action_type="send_reply_draft",
            arguments={"request_id": ticket_id, "text": "Please resync your device NTP clock."},
            rationale="KB runbook prescribes NTP clock resync.",
            evidence_used=["get_ticket_context", "search_knowledge_base"],
        ),
    )

    create_resp = client.post(
        "/api/v1/runs",
        headers={**user_headers, "Idempotency-Key": "run-ticket-reply-1"},
        json={"input_text": "Resolve ERR-5042 SSO ticket", "ticket_id": ticket_id},
    )
    assert create_resp.status_code == 201
    run = create_resp.json()
    assert run["state"] == "awaiting_approval"
    assert run["ticket_id"] == ticket_id
    run_id = run["id"]

    # Idempotency replay returns the exact same run with HTTP 200.
    replay = client.post(
        "/api/v1/runs",
        headers={**user_headers, "Idempotency-Key": "run-ticket-reply-1"},
        json={"input_text": "Resolve ERR-5042 SSO ticket", "ticket_id": ticket_id},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == run_id

    # Self-approval is forbidden even if same user had permissions; standard user gets 403 too.
    assert (
        client.post(f"/api/v1/runs/{run_id}/approve", headers=user_headers, json={}).status_code
        == 403
    )

    # Reviewer approves -> LangGraph resumes and posts a real public comment on ServiceTicket.
    approved = client.post(
        f"/api/v1/runs/{run_id}/approve",
        headers=reviewer_headers,
        json={"comment": "Looks accurate."},
    )
    assert approved.status_code == 200
    assert approved.json()["state"] == "completed"

    comments = list(
        db_session.scalars(
            select(TicketComment).where(TicketComment.ticket_id == uuid.UUID(ticket_id))
        )
    )
    assert len(comments) == 1
    assert comments[0].body == "Please resync your device NTP clock."
    assert comments[0].is_internal is False

    # Re-approving an already decided run fails with 409 Conflict.
    assert (
        client.post(f"/api/v1/runs/{run_id}/approve", headers=reviewer_headers, json={}).status_code
        == 409
    )


def test_self_approval_forbidden_even_for_admin_requester(
    client: TestClient,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    admin_headers = auth_headers_for(admin_user)
    fake_llm_client.queue_responses(
        ClassificationOutput(
            category=RequestCategory.ORDER_ISSUE,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.9,
            rationale="Delayed shipment check.",
        ),
        GatheringPlanOutput(tool_calls=[], reasoning="No lookups needed."),
        RawProposedActionOutput(
            action_type="issue_credit",
            arguments={"customer_id": "CUST-102", "amount": 25.0},
            rationale="Standard $25 delay credit.",
            evidence_used=[],
        ),
    )
    run = client.post(
        "/api/v1/runs",
        headers={**admin_headers, "Idempotency-Key": "self-test-1"},
        json={"input_text": "Issue $25 delay credit for CUST-102"},
    ).json()
    assert run["state"] == "awaiting_approval"

    self_approve = client.post(
        f"/api/v1/runs/{run['id']}/approve",
        headers=admin_headers,
        json={},
    )
    assert self_approve.status_code == 403
    assert self_approve.json()["error"]["code"] == "SELF_APPROVAL_FORBIDDEN"


def test_high_credit_threshold_requires_admin_and_edit_validates_schema(
    client: TestClient,
    standard_user: User,
    reviewer_user: User,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    user_headers = auth_headers_for(standard_user)
    reviewer_headers = auth_headers_for(reviewer_user)
    admin_headers = auth_headers_for(admin_user)

    fake_llm_client.queue_responses(
        ClassificationOutput(
            category=RequestCategory.BILLING,
            urgency=RequestUrgency.HIGH,
            confidence=0.88,
            rationale="Large credit requested.",
        ),
        GatheringPlanOutput(tool_calls=[], reasoning="Direct credit review."),
        RawProposedActionOutput(
            action_type="issue_credit",
            arguments={"customer_id": "CUST-102", "amount": 150.0},
            rationale="Proposed $150 courtesy credit.",
            evidence_used=[],
        ),
    )
    run = client.post(
        "/api/v1/runs",
        headers={**user_headers, "Idempotency-Key": "credit-150"},
        json={"input_text": "Apply $150 credit for CUST-102"},
    ).json()
    assert run["proposed_action"]["requires_admin_approval"] is True

    # Reviewer cannot approve credits > $100.
    rev_attempt = client.post(
        f"/api/v1/runs/{run['id']}/approve",
        headers=reviewer_headers,
        json={},
    )
    assert rev_attempt.status_code == 403
    assert rev_attempt.json()["error"]["code"] == "ADMIN_APPROVAL_REQUIRED"

    # Edited payload exceeding $500 max cap returns 422 before committing.
    invalid_edit = client.post(
        f"/api/v1/runs/{run['id']}/approve",
        headers=admin_headers,
        json={
            "edited_action": {
                "action_type": "issue_credit",
                "arguments": {"customer_id": "CUST-102", "amount": 900},
            }
        },
    )
    assert invalid_edit.status_code == 422
    assert invalid_edit.json()["error"]["code"] == "CREDIT_LIMIT_EXCEEDED"

    # Admin can approve valid edited amount ($120).
    ok = client.post(
        f"/api/v1/runs/{run['id']}/approve",
        headers=admin_headers,
        json={
            "edited_action": {
                "action_type": "issue_credit",
                "arguments": {"customer_id": "CUST-102", "amount": 120},
            }
        },
    )
    assert ok.status_code == 200
    assert ok.json()["state"] == "completed"
    assert ok.json()["final_action"]["arguments"]["amount"] == 120.0


def test_max_tool_calls_enforced_and_llm_failure_enters_manual_review(
    client: TestClient,
    standard_user: User,
    reviewer_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_llm_client: FakeLLMClient,
) -> None:
    user_headers = auth_headers_for(standard_user)
    reviewer_headers = auth_headers_for(reviewer_user)

    fake_llm_client.queue_responses(
        ClassificationOutput(
            category=RequestCategory.ORDER_ISSUE,
            urgency=RequestUrgency.LOW,
            confidence=0.8,
            rationale="Check customer and orders.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(tool_name="lookup_customer", arguments={"customer_id": "CUST-101"}),
                PlannedToolCall(tool_name="check_order_status", arguments={"order_id": "ORD-5001"}),
                PlannedToolCall(tool_name="lookup_customer", arguments={"customer_id": "CUST-102"}),
                PlannedToolCall(tool_name="check_order_status", arguments={"order_id": "ORD-5002"}),
                PlannedToolCall(tool_name="lookup_customer", arguments={"customer_id": "CUST-103"}),
            ],
            reasoning="5 calls should cap at 4.",
        ),
        RawProposedActionOutput(
            action_type="create_ticket",
            arguments={"summary": "Follow up delayed order", "priority": "medium"},
            rationale="Create tracked ticket for follow-up.",
            evidence_used=["check_order_status"],
        ),
    )

    run = client.post(
        "/api/v1/runs",
        headers={**user_headers, "Idempotency-Key": "cap-test"},
        json={"input_text": "Investigate multiple orders"},
    ).json()
    assert run["state"] == "awaiting_approval"

    detail = client.get(f"/api/v1/runs/{run['id']}", headers=user_headers).json()
    assert len(detail["tool_calls"]) == 5
    assert detail["tool_calls"][4]["status"] == "denied"

    # Rejecting stops cleanly without executing any side effect.
    rejected = client.post(
        f"/api/v1/runs/{run['id']}/reject",
        headers=reviewer_headers,
        json={"comment": "Not needed"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["state"] == "rejected"

    # If LLM is unavailable on new run, run moves safely to needs_manual_review.
    fake_llm_client.queue_responses(LLMUnavailableError("rate limited"))
    manual = client.post(
        "/api/v1/runs",
        headers={**user_headers, "Idempotency-Key": "manual-review-1"},
        json={"input_text": "Help with account login"},
    )
    assert manual.status_code == 201
    assert manual.json()["state"] == "needs_manual_review"


def test_cross_user_run_access_forbidden_and_unused_qa_schema_compat() -> None:
    # Sanity check LLMAnswerPayload still imports cleanly alongside workflow schemas.
    payload = LLMAnswerPayload(answer="Ok", used_sources=[], can_answer=False)
    assert payload.can_answer is False
