# Architecture & Design Decisions

## 1. Unified Platform with Embedded FastMCP vs. Separate Microservices
- **Decision:** Package Auth, Knowledge Base RAG, Service Tickets, and the LangGraph HITL Agent into one FastAPI backend + React frontend monorepo, and mount FastMCP directly at `/mcp`.
- **Reason:** Eliminates cross-service JWT synchronization, sleeping free-tier cold starts between services, and duplicate user tables while still exposing a real MCP protocol boundary (`post_public_ticket_reply` enforces an `AgentApproval` UUID in PostgreSQL).
- **Alternatives:** Keeping 4 standalone repositories (`service-desk`, `rag-knowledge-assistant`, `approval-agent`, `ops-mcp-server`). Better if independent teams scale services separately, but slower and fragiler on free cloud tiers.

## 2. Synchronous SQLAlchemy 2.x Sessions vs. Async SQLAlchemy
- **Decision:** Use synchronous SQLAlchemy sessions (`SessionLocal`) with standard FastAPI `def` route handlers and explicit `SELECT ... FOR UPDATE` locks, confining async HTTP to outbound LLM/MCP boundaries where needed.
- **Reason:** Synchronous Postgres sessions keep Alembic, LangGraph `PostgresSaver`, transaction isolation, and test fixture rollbacks straightforward without greenlet/event-loop pitfalls (`MissingGreenlet`).
- **Alternatives:** Async SQLAlchemy (`asyncpg`). Offers higher concurrency under thousands of idle DB waits, at the cost of extra session-management complexity.

## 3. In-Memory JWT + Rotating `httpOnly` Refresh Cookies
- **Decision:** Store the 30-minute access token strictly in React memory (`useState`) while persisting sessions via a SHA-256-hashed opaque cookie scoped to `/api/v1/auth` with single-use rotation and reuse revocation.
- **Reason:** Protects access tokens from XSS `localStorage` exfiltration while preserving reload persistence. A single-flight module promise (`inFlightStartupRestore`) prevents React 19 `StrictMode` double mounts from racing the rotating cookie.
- **Alternatives:** Saving JWTs in `localStorage` (vulnerable to XSS) or skipping refresh rotation (stale stolen cookies remain valid).

## 4. Hybrid RAG Retrieval (150-Token Chunks + RRF) & Optional FlashRank
- **Decision:** Chunk text into `150` tokens (`25` overlap), maintain a `pgvector` HNSW cosine index plus a persisted generated `tsvector` GIN index on `chunks`, combine ranks via Reciprocal Rank Fusion (`1 / (60 + rank)`), and keep FlashRank ONNX optional via `RERANKER_ENABLED`.
- **Reason:** On our limited internal 45-question answer-or-abstain evaluation, correct decisions rose from `32/45` (`71%`) with 600-token vector-only search to `44/45` (`98%`) with 150-token Hybrid RRF and two-stage abstention, which also catches exact error codes like `ERR-5042`. This is not a measure of general application accuracy. Keeping FlashRank optional avoids heavy model downloads during lightweight tests and cold deploys.
- **Alternatives:** Larger 600-token vector-only chunks (blurred multi-topic runbooks and missed exact identifiers) or heavy PyTorch cross-encoders (excess RAM overhead).

## 5. Two-Stage Prompt Injection & Privacy Guardrails
- **Decision:** Enforce document visibility (`visibility = 'shared' OR owner_id = user.id`) and `is_internal` ticket comment filtering inside SQL `WHERE` clauses before `LIMIT`, wrap untrusted chunks/tickets in XML boundary delimiters (`<context>` / `<untrusted_input>`), and verify LLM citation indices against retrieved chunks.
- **Reason:** Filtering in Python after `LIMIT` can drop authorized records or leak private notes into LLM prompts.

## 6. Redis Cache & Rate Limit Graceful Degradation
- **Decision:** Use Redis ZSET sliding-window rate limits, a 30s dashboard stats cache, and an optional ingestion job queue—each catching `(RedisError, OSError)` to fall back transparently to in-memory or direct PostgreSQL/BackgroundTasks paths.
- **Reason:** Prevents temporary Redis restarts or local development without Redis from taking down ticketing or login endpoints.

## 7. LangGraph `PostgresSaver` Checkpointing & Row-Locked Approvals
- **Decision:** Run `classify -> gather -> propose -> approval_gate -> execute` with LangGraph `interrupt()` backed by `PostgresSaver` (`checkpoints` tables), locking runs via `SELECT ... FOR UPDATE`, forbidding self-approval (`requester_id != actor.id`), requiring admin role for simulated credits > `$100`, and recording unique `exec:<run_id>` keys.
- **Reason:** Keeps paused approvals durable across server restarts while guaranteeing concurrent approval requests or network retries never execute an action twice.

## 8. Key Database Indexes
- `ix_users_email` (unique): fast login lookup and duplicate email prevention.
- `ix_refresh_tokens_token_hash`: O(1) cookie verification during rotation/logout.
- `ix_chunks_embedding_hnsw` (`vector_cosine_ops`) & `ix_chunks_tsv_gin`: fast hybrid semantic + full-text retrieval.
- `ix_service_tickets_title_trgm` (`gin_trgm_ops`), `status`, `priority`, `assigned_to`, `created_by`: supports sub-second admin queue filtering and substring/typo search.
- `ix_agent_runs_state` & `ix_agent_audit_logs_run_id`: fast pending-approval queue rendering and per-run audit timeline queries.
