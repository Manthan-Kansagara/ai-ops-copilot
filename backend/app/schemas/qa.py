import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LLMAnswerPayload(BaseModel):
    """Structured JSON returned by the LLM for grounded RAG responses."""

    answer: str = Field(min_length=1, max_length=10000)
    used_sources: list[int] = Field(default_factory=list)
    can_answer: bool


class CitationItem(BaseModel):
    """Server-verified citation built exclusively from stored chunk metadata."""

    index: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_number: int | None
    snippet: str
    score: float


class AnswerResult(BaseModel):
    """Final grounded answer payload produced by qa_service."""

    answer: str
    citations: list[CitationItem]
    closest_sources: list[CitationItem] = Field(default_factory=list)
    can_answer: bool
    abstained: bool
    latency_ms: int


class KnowledgeSearchRequest(BaseModel):
    """Stateless query request restricted to shared knowledge-base documents."""

    query: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    include_answer: bool = True

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("query must be at least 3 non-whitespace characters.")
        return cleaned


class KnowledgeSearchResponse(BaseModel):
    """Grounded shared-KB search result for ticket deflection and MCP tools."""

    query: str
    abstained: bool
    answer: str | None = None
    citations: list[CitationItem] = Field(default_factory=list)
    latency_ms: int


class EvalRunResponse(BaseModel):
    """Public summary of a stored RAG evaluation benchmark run."""

    model_config = ConfigDict(from_attributes=True)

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
    details: dict[str, Any] | None = None
    created_at: datetime
