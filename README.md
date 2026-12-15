# AI Ops Copilot

Unified full-stack operations platform uniting multi-user service ticketing and SLA tracking, a hybrid-search RAG knowledge base, a human-approved LangGraph workflow agent with an embedded FastMCP server, and an operations/eval analytics dashboard in one deployable monorepo.

- **Deployment:** Ready for Render (Docker web service + PostgreSQL/pgvector + Redis) and Vercel (React SPA + `/api/*` and `/mcp` rewrites); local stack runs via Docker Compose + FastAPI + Vite.

## Key Features

- **Unified Auth & RBAC (`user`, `reviewer`, `admin`):** Argon2id password hashing, 30-minute in-memory JWT access tokens, and rotating `httpOnly` refresh cookies with single-use reuse family revocation.
- **Service Desk, SLA Timers & Deflection:** Priority-based SLA deadlines (`urgent` 4h, `high` 24h, `medium` 72h, `low` 120h), Overdue queue filter, `pg_trgm` fuzzy search, validated status state machine, SQL-enforced `is_internal` staff notes, pre-submission KB deflection, LLM triage suggestions (`503` fallback), Redis 30s dashboard stats cache (safe DB fallback), and formula-neutralized CSV export.
- **Hybrid RAG Knowledge Base:** Multi-format ingestion (PDF, DOCX, TXT, MD up to 10 MB with magic-byte checks and SHA-256 deduplication), overlapping 150-token chunks, `pgvector` HNSW + computed `tsvector` GIN hybrid search merged via Reciprocal Rank Fusion (RRF), optional FlashRank ONNX reranker, Redis ingestion queue (`BackgroundTasks` fallback), two-stage abstention, and verified inline citations.
- **Human-Approved LangGraph Agent & Embedded FastMCP (`/mcp`):** Multi-step graph (`classify -> gather -> propose -> interrupt() -> execute`) with PostgreSQL checkpoints (`PostgresSaver`), max 4 read-only tool calls per run, server-side guardrails (no self-approval, admin-only sign-off for simulated credits above `$100`, schema re-validation after edits, `SELECT ... FOR UPDATE`, idempotency keys, append-only audit trail), and a mounted FastMCP server exposing 4 read-only tools and 1 approval-gated write tool (`post_public_ticket_reply`).
- **Operations & Eval Analytics Dashboard:** Admin telemetry page with Recharts visualizations for SLA compliance, 14-day ticket demand, RAG benchmark progression (`eval_runs`), and non-secret observability flags (Langfuse, LangSmith, Redis, FlashRank, `/mcp`).

## Tech Stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, Vite 8, TypeScript (strict), Tailwind CSS v4, shadcn/ui primitives, TanStack Query, React Router, Recharts, Lucide Icons |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x (sync), Alembic |
| Database & Cache | PostgreSQL 16 (`pgvector`, `pg_trgm`), Redis 7 (rate limiting, caching, optional worker queue) |
| AI & Agent Layer | OpenAI-compatible LLM & Embeddings interface, LangGraph (`PostgresSaver`), FastMCP (`streamable-http` mounted at `/mcp`), FlashRank ONNX (optional), Langfuse & LangSmith hooks |
| Quality & CI | pytest, HTTPX, ruff, mypy, Vitest, React Testing Library, ESLint, Prettier, Playwright, GitHub Actions |

## Architecture Overview

```mermaid
flowchart LR
    UI["React + Vite Frontend"] -->|"/api/v1/*"| API["FastAPI Backend"]
    MCPClient["External MCP Client"] -->|"/mcp (streamable-http)"| MCP["Embedded FastMCP Server"]
    API --> Services["Domain Services (Auth, Tickets, RAG, Agent)"]
    MCP --> Services
    Services --> PG["PostgreSQL 16 (pgvector + pg_trgm + LangGraph Checkpoints)"]
    Services --> Redis["Redis 7 (Rate Limits, Cache, Ingestion Queue)"]
    Services --> LLM["LLM & Embeddings Provider (Timeouts + Retries + Fallback)"]
    Services -.-> Telemetry["Langfuse / LangSmith (Sanitized Metadata Only)"]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for component flow, data model ER diagram, and folder layout, and [DECISIONS.md](DECISIONS.md) for architecture tradeoffs.

## Run Locally

### Prerequisites
- Docker Desktop (PostgreSQL `pgvector:pg16` + Redis)
- Python 3.12+ with `uv`
- Node.js 22+ with `npm`

### 1. Start Databases and Configure Environment

Windows (PowerShell):
```powershell
Copy-Item .env.example .env
docker compose up -d --wait
```

macOS / Linux:
```bash
cp .env.example .env
docker compose up -d --wait
```

*(Optional: add `LLM_API_KEY` and `EMBEDDING_API_KEY` to `.env` for live model calls; without keys, health, auth, ticketing, seeded data, and fallback behaviors still operate cleanly.)*

### 2. Migrate, Seed, and Start Backend

```powershell
cd backend
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed
uv run uvicorn app.main:app --reload --port 8000
```

### 3. Start Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Interactive OpenAPI docs live at `http://localhost:8000/docs` and mounted MCP streamable-HTTP lives at `http://localhost:8000/mcp`.

## Demo Credentials (Fake Seed Data)

| Role | Email | Password | Capabilities |
|---|---|---|---|
| Admin | `admin@example.com` | `AdminDemoPassword123!` | Full access: Tickets (including internal notes & CSV export), KB, Agent Approvals (including credits > `$100`), Analytics |
| Reviewer | `reviewer@example.com` | `ReviewerDemoPassword123!` | Ticket triage & internal notes, KB, Agent Approvals (up to `$100` credit) |
| User | `priya@example.com` | `UserDemoPassword123!` | Create/view own tickets, trigger Copilot runs, query shared/own KB |
| User | `sam@example.com` | `UserDemoPassword123!` | Second standard user account for isolation and cross-user testing |

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5437/ai_ops_copilot` | Primary PostgreSQL URI |
| `TEST_DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5437/ai_ops_copilot_test` | Isolated pytest database URI |
| `REDIS_URL` | `""` | Redis URI for rate limits, stats cache, and worker queue (empty = safe in-memory fallback) |
| `JWT_SECRET` | Dev string in `.env.example` | HS256 signing secret (required >= 32 chars in production) |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY` | `groq`, `openai/gpt-oss-20b` | Chat completion provider settings behind `app/llm/` interface |
| `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY` | `openai`, `text-embedding-3-small` | Vector embedding settings |
| `RETRIEVAL_MODE`, `CHUNK_SIZE_TOKENS`, `RERANKER_ENABLED` | `hybrid`, `150`, `false` | RAG search mode, chunking size, and FlashRank toggle |
| `LANGGRAPH_CHECKPOINTER`, `MAX_TOOL_CALLS_PER_RUN`, `CREDIT_APPROVAL_ADMIN_THRESHOLD` | `postgres`, `4`, `100.0` | Agent checkpoint persistence and server-side safety bounds |
| `LANGFUSE_ENABLED`, `LANGCHAIN_TRACING_V2` | `false`, `false` | Optional sanitized observability toggles (never logs raw document text) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |

## Running Tests & Quality Checks

Backend checks (`backend/`):
```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest -v
```

Frontend checks (`frontend/`):
```powershell
npm run lint
npm run format:check
npm run typecheck
npm test
npm run build
```

Playwright end-to-end test (`frontend/`, requires running Docker Postgres + seeded DB):
```powershell
npx playwright install chromium
npm run test:e2e
```

## API Surface Overview

- `GET /` & `GET /api/v1/health`: Service metadata and PostgreSQL connectivity check.
- `/api/v1/auth/*`: `register`, `login`, `refresh`, `logout`, `me`.
- `/api/v1/documents/*`, `/api/v1/conversations/*`, `/api/v1/knowledge/*`: Multi-user upload, hybrid Q&A chat, feedback, shared search, and benchmark history.
- `/api/v1/tickets/*`: CRUD, queues, SLA indicators, deflection, triage suggestion, comments, activity, dashboard stats, and admin CSV export.
- `/api/v1/runs/*` & `/api/v1/audit/runs/{id}`: Trigger Copilot workflows, inspect tool calls, approve/edit/reject runs, and view audit logs.
- `GET /api/v1/analytics/overview`: Admin telemetry, SLA/agent breakdown, RAG eval metrics, and sanitized integration status.
- `/mcp`: Embedded FastMCP server (`get_platform_health`, `search_shared_knowledge`, `list_service_tickets`, `get_ticket_public_details`, `post_public_ticket_reply`).

## Known Limitations & Future Improvements

- **Simulated billing side effects:** `issue_credit` records an idempotent audit/execution trail rather than calling an external payment gateway.
- **Single-region synchronous DB sessions:** Selected for clarity and deterministic transaction locks; high-write scale would split read replicas or move heavy document ingestion to dedicated worker pods.
- **Next additions:** Redis-backed distributed rate limiting across multiple backend replicas, webhook/email notifications for overdue SLA escalations, and expanding Playwright E2E coverage to multi-user approval flows.
