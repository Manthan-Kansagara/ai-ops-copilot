# System Architecture

## Component Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend (React 19 + Vite + TypeScript)"]
        Login["Auth & Role Guard"]
        TicketsUI["Tickets & KB Deflection UI"]
        KnowledgeUI["Knowledge Base & Cited Q&A"]
        ApprovalsUI["HITL Approvals Inbox"]
        AnalyticsUI["Operations & Eval Analytics (Recharts)"]
    end

    subgraph Backend["FastAPI Monolith + Embedded MCP"]
        Routers["REST Routers (/api/v1/*)"]
        MCP["FastMCP Server (/mcp)"]
        AuthSvc["Auth & Refresh Service"]
        TicketSvc["Tickets, SLA & CSV Service"]
        RAGSvc["Ingestion, Hybrid Search & QA Service"]
        AgentSvc["LangGraph HITL & Tool Registry"]
    end

    subgraph Data["Storage & External Dependencies"]
        PG["PostgreSQL 16 (pgvector, pg_trgm, Checkpoints)"]
        Redis["Redis 7 (Rate Limit, Stats Cache, Queue)"]
        LLM["OpenAI-Compatible LLM & Embeddings"]
    end

    Client -->|"HTTPS JSON + httpOnly Cookie"| Routers
    MCP --> AgentSvc
    MCP --> TicketSvc
    MCP --> RAGSvc
    Routers --> AuthSvc
    Routers --> TicketSvc
    Routers --> RAGSvc
    Routers --> AgentSvc
    AuthSvc --> PG
    TicketSvc --> PG
    TicketSvc --> Redis
    RAGSvc --> PG
    RAGSvc --> Redis
    AgentSvc --> PG
    TicketSvc --> LLM
    RAGSvc --> LLM
    AgentSvc --> LLM
```

## Ticket Deflection + HITL Copilot Flow

```mermaid
sequenceDiagram
    actor User
    participant UI as Tickets & Approvals UI
    participant API as FastAPI Backend
    participant RAG as Hybrid RAG (pgvector + FTS)
    participant LG as LangGraph (PostgresSaver)
    actor Reviewer

    User->>UI: Types issue & clicks "Check KB for fix"
    UI->>API: POST /api/v1/tickets/deflect
    API->>RAG: Shared-only hybrid search + cited answer
    RAG-->>UI: Grounded fix steps (or safe fallback)

    User->>UI: Files ticket & clicks "Run AI Copilot"
    UI->>API: POST /api/v1/runs (Idempotency-Key)
    API->>LG: Start graph (classify -> gather <=4 tools -> propose)
    LG->>RAG: search_knowledge_base (shared docs only)
    LG-->>API: interrupt() saves checkpoint -> state = awaiting_approval

    Reviewer->>UI: Opens /approvals & clicks "Approve & Execute"
    UI->>API: POST /api/v1/runs/{id}/approve
    API->>API: SELECT FOR UPDATE + no self-approval + role checks
    API->>LG: Command(resume="approved")
    LG->>API: Posts public comment / executes action (exec:{run_id})
```

## Data Model (ER Diagram)

```mermaid
erDiagram
    users ||--o{ refresh_tokens : owns
    users ||--o{ documents : uploads
    documents ||--o{ chunks : contains
    users ||--o{ conversations : starts
    conversations ||--o{ messages : holds
    users ||--o{ service_tickets : files
    service_tickets ||--o{ ticket_comments : has
    service_tickets ||--o{ ticket_activity : logs
    users ||--o{ agent_runs : requests
    service_tickets ||--o{ agent_runs : links
    agent_runs ||--o{ agent_tool_calls : records
    agent_runs ||--o| agent_approvals : receives
    agent_runs ||--o| agent_executions : performs
    agent_runs ||--o{ agent_audit_logs : writes
```

## Repository Folder Guide

- `backend/app/api/`: HTTP route handlers, request validation, FastAPI dependency injection, and RBAC checks (`auth`, `documents`, `conversations`, `knowledge`, `tickets`, `runs`, `audit`, `analytics`, `health`).
- `backend/app/services/`: Pure business rules separated from HTTP (SLA math, hybrid RRF retrieval, state machines, LangGraph orchestration, idempotent execution, CSV sanitization).
- `backend/app/models/`: SQLAlchemy 2.x tables, check constraints, and vector/GIN/trigram indexes.
- `backend/app/schemas/`: Pydantic v2 request/response contracts (no ORM objects leaked to responses).
- `backend/app/llm/`: Provider interface (`LLMClient`), embeddings client, sanitized telemetry wrappers, and versioned prompt templates under `prompts/`.
- `backend/app/tools/`: Allowlisted read-only tools and side-effect schemas used by the agent.
- `backend/app/mcp/`: Embedded FastMCP server mounted at `/mcp` enforcing shared-KB/public-comment boundaries and approval references.
- `backend/migrations/`: Sequential Alembic migrations (`0001` through `0004`).
- `backend/eval/`: Internal 45-question dataset (`dataset.jsonl`), sample corpus (`docs/`), and `run_eval.py` benchmark runner.
- `backend/scripts/`: Idempotent demo seeding (`seed.py`) and optional Redis ingestion worker (`ingestion_worker.py`).
- `frontend/src/`: React 19 UI split into `api/` (typed fetch clients), `hooks/` (TanStack Query & auth/theme context), `components/` (`AppShell`, `ProtectedRoute`, `shadcn/ui`), `pages/`, and `tests/`.
- `frontend/e2e/`: Playwright Chromium browser walkthrough against live PostgreSQL + Redis + FastAPI + Vite.
