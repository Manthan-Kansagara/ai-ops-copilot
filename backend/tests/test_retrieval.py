import uuid

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.chunk import EMBEDDING_DIMENSION, Chunk
from app.models.document import Document, DocumentStatus, DocumentVisibility
from app.models.user import User
from app.services.reranker_service import FlashRankReranker
from app.services.retrieval_service import (
    RetrievedChunk,
    fuse_rrf,
    retrieve_chunks,
    retrieve_vector_chunks,
)
from tests.conftest import FakeEmbedder


def _unit_vec(first: float, second: float = 0.0) -> list[float]:
    vec = [0.0] * EMBEDDING_DIMENSION
    vec[0] = first
    vec[1] = second
    norm = sum(v * v for v in vec) ** 0.5
    return [v / norm for v in vec]


def seed_doc_with_chunk(
    db: Session,
    *,
    owner: User,
    title: str,
    content: str,
    embedding: list[float],
    visibility: DocumentVisibility = DocumentVisibility.PRIVATE,
    status: DocumentStatus = DocumentStatus.READY,
) -> tuple[Document, Chunk]:
    doc = Document(
        owner_id=owner.id,
        title=title,
        original_filename=f"{title.lower().replace(' ', '_')}.txt",
        stored_filename=f"{uuid.uuid4().hex}.txt",
        file_type="txt",
        file_size=max(1, len(content)),
        file_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        status=status.value,
        visibility=visibility.value,
        page_count=1,
    )
    db.add(doc)
    db.flush()

    chunk = Chunk(
        document_id=doc.id,
        chunk_index=0,
        content=content,
        page_number=1,
        char_start=0,
        char_end=len(content),
        embedding=embedding,
        embedding_model="text-embedding-3-small",
        token_estimate=max(1, len(content) // 4),
    )
    db.add(chunk)
    db.commit()
    return doc, chunk


def test_user_cannot_retrieve_other_users_private_chunks(
    db_session: Session,
    standard_user: User,
    second_user: User,
    admin_user: User,
) -> None:
    query_vec = _unit_vec(1.0, 0.0)
    seed_doc_with_chunk(
        db_session,
        owner=standard_user,
        title="Secret HR Memo",
        content="Confidential executive compensation plan.",
        embedding=query_vec,
        visibility=DocumentVisibility.PRIVATE,
    )

    assert (
        retrieve_vector_chunks(
            db_session,
            query_embedding=query_vec,
            current_user=second_user,
            top_k=5,
        )
        == []
    )

    admin_hits = retrieve_vector_chunks(
        db_session,
        query_embedding=query_vec,
        current_user=admin_user,
        top_k=5,
    )
    assert len(admin_hits) == 1
    assert admin_hits[0].document_title == "Secret HR Memo"


def test_sql_access_filter_runs_before_limit_and_handles_shared_only(
    db_session: Session,
    standard_user: User,
    second_user: User,
) -> None:
    for idx in range(3):
        seed_doc_with_chunk(
            db_session,
            owner=standard_user,
            title=f"Private {idx}",
            content=f"Private content {idx}",
            embedding=_unit_vec(1.0, 0.0),
            visibility=DocumentVisibility.PRIVATE,
        )

    seed_doc_with_chunk(
        db_session,
        owner=second_user,
        title="Second Ready",
        content="Accessible chunk for second user.",
        embedding=_unit_vec(0.8, 0.6),
        visibility=DocumentVisibility.PRIVATE,
        status=DocumentStatus.READY,
    )

    # SQL filter must exclude standard_user's closer chunks BEFORE LIMIT 1 runs.
    hits = retrieve_vector_chunks(
        db_session,
        query_embedding=_unit_vec(1.0, 0.0),
        current_user=second_user,
        top_k=1,
    )
    assert [hit.document_title for hit in hits] == ["Second Ready"]

    # shared_only=True excludes even second_user's own private document.
    shared_hits = retrieve_vector_chunks(
        db_session,
        query_embedding=_unit_vec(0.8, 0.6),
        current_user=second_user,
        top_k=5,
        shared_only=True,
    )
    assert shared_hits == []


def test_hybrid_retrieval_finds_keyword_match_when_vector_is_weak(
    db_session: Session,
    standard_user: User,
    test_settings: Settings,
    fake_embedder: FakeEmbedder,
) -> None:
    seed_doc_with_chunk(
        db_session,
        owner=standard_user,
        title="Runbook ERR-5042",
        content="ERR-5042 indicates SSO token clock skew exceeding 180 seconds.",
        embedding=_unit_vec(0.0, 1.0),
        visibility=DocumentVisibility.SHARED,
    )

    hits = retrieve_chunks(
        db_session,
        query="What does ERR-5042 indicate?",
        current_user=standard_user,
        embedder=fake_embedder,
        settings=test_settings,
    )
    assert len(hits) == 1
    assert hits[0].document_title == "Runbook ERR-5042"
    assert hits[0].keyword_score is not None and hits[0].keyword_score > 0


def test_fuse_rrf_prioritizes_chunks_matching_both_signals() -> None:
    shared_id = uuid.uuid4()
    vec_only_id = uuid.uuid4()
    kw_only_id = uuid.uuid4()

    vec_hits = [
        RetrievedChunk(vec_only_id, uuid.uuid4(), "Vec", 1, 0, "vec", 0.9, 1, vector_score=0.9),
        RetrievedChunk(shared_id, uuid.uuid4(), "Both", 1, 0, "both", 0.8, 2, vector_score=0.8),
    ]
    kw_hits = [
        RetrievedChunk(kw_only_id, uuid.uuid4(), "Kw", 1, 0, "kw", 0.7, 1, keyword_score=0.7),
        RetrievedChunk(shared_id, uuid.uuid4(), "Both", 1, 0, "both", 0.6, 2, keyword_score=0.6),
    ]

    fused = fuse_rrf(vec_hits, kw_hits, top_k=3)
    assert fused[0].chunk_id == shared_id


def test_flashrank_reranker_reorders_candidates_and_falls_back_on_error() -> None:
    class _FakeRanker:
        def rerank(self, _request: object) -> list[dict[str, object]]:
            return [{"id": 1, "score": 0.94}, {"id": 0, "score": 0.12}]

    chunks = [
        RetrievedChunk(uuid.uuid4(), uuid.uuid4(), "Distractor", 1, 0, "unrelated", 0.5, 1),
        RetrievedChunk(uuid.uuid4(), uuid.uuid4(), "Exact", 1, 0, "answer", 0.4, 2),
    ]
    reranker = FlashRankReranker(ranker=_FakeRanker())
    ordered = reranker.rerank(query="answer", chunks=chunks, top_k=2)
    assert [item.document_title for item in ordered] == ["Exact", "Distractor"]

    class _BrokenRanker:
        def rerank(self, _request: object) -> list[dict[str, object]]:
            raise RuntimeError("onnx failed")

    fallback = FlashRankReranker(ranker=_BrokenRanker()).rerank(
        query="answer", chunks=chunks, top_k=2
    )
    assert [item.document_title for item in fallback] == ["Distractor", "Exact"]
