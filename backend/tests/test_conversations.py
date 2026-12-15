import uuid
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.document import DocumentVisibility
from app.models.user import User
from app.schemas.qa import LLMAnswerPayload
from tests.conftest import FakeEmbedder, FakeLLMClient
from tests.test_retrieval import seed_doc_with_chunk


def test_knowledge_and_conversations_require_authentication(client: TestClient) -> None:
    convo_id = uuid.uuid4()
    msg_id = uuid.uuid4()
    assert client.post("/api/v1/conversations", json={}).status_code == 401
    assert client.get("/api/v1/conversations").status_code == 401
    assert client.get(f"/api/v1/conversations/{convo_id}").status_code == 401
    assert (
        client.post(
            f"/api/v1/conversations/{convo_id}/messages", json={"question": "hi"}
        ).status_code
        == 401
    )
    assert (
        client.post(f"/api/v1/messages/{msg_id}/feedback", json={"rating": "up"}).status_code == 401
    )
    assert (
        client.post("/api/v1/knowledge/search", json={"query": "reset password"}).status_code == 401
    )
    assert client.get("/api/v1/knowledge/eval-runs").status_code == 401


def test_create_ask_followup_feedback_and_owner_isolation(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    second_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_embedder: FakeEmbedder,
    fake_llm_client: FakeLLMClient,
) -> None:
    headers = auth_headers_for(standard_user)
    other_headers = auth_headers_for(second_user)

    question = "What is the daily meal allowance?"
    vec = fake_embedder.embed_texts([question])[0]
    seed_doc_with_chunk(
        db_session,
        owner=standard_user,
        title="Travel Policy",
        content="Daily meal allowance is $65 per day and hotels are capped at $220 per night.",
        embedding=vec,
        visibility=DocumentVisibility.PRIVATE,
    )

    convo_resp = client.post("/api/v1/conversations", headers=headers, json={})
    assert convo_resp.status_code == 201
    convo_id = convo_resp.json()["id"]

    fake_llm_client.canned_payload = LLMAnswerPayload(
        answer="The daily meal allowance is $65 per day [1].",
        used_sources=[1],
        can_answer=True,
    )
    ask_resp = client.post(
        f"/api/v1/conversations/{convo_id}/messages",
        headers=headers,
        json={"question": question},
    )
    assert ask_resp.status_code == 201
    assistant_msg = ask_resp.json()["assistant_message"]
    assert assistant_msg["abstained"] is False
    assert len(assistant_msg["citations"]) == 1
    assert assistant_msg["citations"][0]["document_title"] == "Travel Policy"

    # Other user cannot read or submit feedback on standard_user's conversation.
    assert client.get(f"/api/v1/conversations/{convo_id}", headers=other_headers).status_code == 403
    assert (
        client.post(
            f"/api/v1/messages/{assistant_msg['id']}/feedback",
            headers=other_headers,
            json={"rating": "down"},
        ).status_code
        == 403
    )

    fb_resp = client.post(
        f"/api/v1/messages/{assistant_msg['id']}/feedback",
        headers=headers,
        json={"rating": "up", "comment": "Helpful"},
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["rating"] == "up"


def test_abstains_when_ungrounded_and_returns_503_when_ai_fails(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_embedder: FakeEmbedder,
    fake_llm_client: FakeLLMClient,
) -> None:
    headers = auth_headers_for(standard_user)
    convo_id = client.post("/api/v1/conversations", headers=headers, json={}).json()["id"]

    # No matching documents -> immediate abstention without calling the LLM.
    fake_llm_client.calls.clear()
    no_docs = client.post(
        f"/api/v1/conversations/{convo_id}/messages",
        headers=headers,
        json={"question": "Unmatched topic xyzzy123?"},
    )
    assert no_docs.status_code == 201
    assert no_docs.json()["assistant_message"]["abstained"] is True
    assert fake_llm_client.calls == []

    # Shared doc exists, but LLM fails -> safe 503 envelope.
    question = "What does ERR-5042 mean?"
    seed_doc_with_chunk(
        db_session,
        owner=standard_user,
        title="Shared Runbook",
        content="ERR-5042 indicates SSO token clock skew.",
        embedding=fake_embedder.embed_texts([question])[0],
        visibility=DocumentVisibility.SHARED,
    )
    fake_llm_client.fail_with = "upstream timeout"
    failed = client.post(
        "/api/v1/knowledge/search",
        headers=headers,
        json={"query": question, "include_answer": True},
    )
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "AI_UNAVAILABLE"


def test_knowledge_search_uses_shared_docs_only(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    second_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
    fake_embedder: FakeEmbedder,
    fake_llm_client: FakeLLMClient,
) -> None:
    query = "How do I reset my MFA device?"
    vec = fake_embedder.embed_texts([query])[0]

    # Second user's private note should not leak into shared knowledge search.
    seed_doc_with_chunk(
        db_session,
        owner=second_user,
        title="Private Notes",
        content="Private MFA secret backup note.",
        embedding=vec,
        visibility=DocumentVisibility.PRIVATE,
    )
    seed_doc_with_chunk(
        db_session,
        owner=standard_user,
        title="MFA Guide",
        content="Run Reset MFA Device from the SSO portal after verifying two backup codes.",
        embedding=vec,
        visibility=DocumentVisibility.SHARED,
    )

    fake_llm_client.canned_payload = LLMAnswerPayload(
        answer="Use Reset MFA Device in the SSO portal [1].",
        used_sources=[1],
        can_answer=True,
    )
    resp = client.post(
        "/api/v1/knowledge/search",
        headers=auth_headers_for(second_user),
        json={"query": query, "include_answer": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["abstained"] is False
    assert [item["document_title"] for item in body["citations"]] == ["MFA Guide"]
