import uuid
from collections.abc import Callable
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.models.chunk import Chunk
from app.models.document import Document, DocumentStatus, DocumentVisibility
from app.models.ticket import ServiceTicket, TicketComment
from app.models.user import User
from app.models.workflow import AgentApproval, AgentRun, ApprovalDecision
from app.schemas.ticket import TicketCommentCreate
from app.services import sla_service, ticket_service

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

SIDE_EFFECT_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=True,
    idempotentHint=False,
    openWorldHint=False,
)


def _error_payload(code: str, status_code: int, message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {
            "code": code,
            "status_code": status_code,
            "message": message,
        },
    }


def create_mcp_server(
    *,
    settings: Settings | None = None,
    session_factory: Callable[[], Session] | None = None,
) -> FastMCP:
    """Create the embedded FastMCP server exposing read-only and HITL-gated ops tools."""
    _ = settings or get_settings()
    make_session = session_factory or SessionLocal

    mcp = FastMCP(
        name="ai-ops-copilot",
        instructions=(
            "Embedded operations MCP server for AI Ops Copilot. Read-only tools access shared "
            "knowledge docs and non-internal ticket details. Write tools require a valid approved "
            "agent run UUID in approval_reference."
        ),
        streamable_http_path="/",
        json_response=True,
        stateless_http=True,
        # FastAPI runs behind CORS and reverse proxies; allow proxy/TestClient Host headers.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    def get_platform_health() -> dict[str, Any]:
        """Verify PostgreSQL connectivity for the unified AI Ops Copilot backend."""
        with make_session() as db:
            db.execute(text("SELECT 1"))
        return {"ok": True, "database": "ok"}

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    def search_shared_knowledge(query: str, limit: int = 5) -> dict[str, Any]:
        """Search ready shared-only knowledge chunks using PostgreSQL full-text search."""
        cleaned = query.strip()
        if len(cleaned) < 2:
            return _error_payload("VALIDATION_ERROR", 422, "query must be at least 2 characters.")
        cap = min(max(limit, 1), 10)
        with make_session() as db:
            ts_query = func.plainto_tsquery("english", cleaned)
            rank_expr = func.ts_rank_cd(Chunk.tsv, ts_query)
            rows = db.execute(
                select(Chunk, Document.title, rank_expr.label("score"))
                .join(Document, Chunk.document_id == Document.id)
                .where(
                    and_(
                        Document.status == DocumentStatus.READY.value,
                        Document.visibility == DocumentVisibility.SHARED.value,
                        Chunk.tsv.op("@@")(ts_query),
                    )
                )
                .order_by(rank_expr.desc())
                .limit(cap)
            ).all()
            return {
                "ok": True,
                "query": cleaned,
                "results": [
                    {
                        "chunk_id": str(chunk.id),
                        "document_id": str(chunk.document_id),
                        "document_title": title,
                        "snippet": chunk.content[:240],
                        "score": round(float(score), 4),
                    }
                    for chunk, title, score in rows
                ],
            }

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    def list_service_tickets(
        status: str | None = None,
        overdue_only: bool = False,
        limit: int = 20,
    ) -> dict[str, Any]:
        """List service tickets with computed SLA due timestamps and overdue status."""
        cap = min(max(limit, 1), 50)
        with make_session() as db:
            stmt = select(ServiceTicket)
            if status:
                stmt = stmt.where(ServiceTicket.status == status.strip().lower())
            if overdue_only:
                stmt = stmt.where(sla_service.sql_active_overdue_filter())
            rows = list(db.scalars(stmt.order_by(ServiceTicket.created_at.desc()).limit(cap)))
            return {
                "ok": True,
                "items": [
                    {
                        "id": str(t.id),
                        "title": t.title,
                        "category": t.category,
                        "priority": t.priority,
                        "status": t.status,
                        "due_at": sla_service.compute_due_at(t.priority, t.created_at).isoformat(),
                        "is_overdue": sla_service.compute_is_overdue(
                            t.priority, t.status, t.created_at
                        ),
                    }
                    for t in rows
                ],
            }

    @mcp.tool(annotations=READ_ONLY_ANNOTATIONS)
    def get_ticket_public_details(ticket_id: str) -> dict[str, Any]:
        """Fetch a service ticket and its public (non-internal) comments by UUID."""
        try:
            ticket_uuid = uuid.UUID(ticket_id.strip())
        except ValueError:
            return _error_payload("INVALID_UUID", 422, "ticket_id must be a valid UUID.")

        with make_session() as db:
            ticket = db.get(ServiceTicket, ticket_uuid)
            if ticket is None:
                return _error_payload("TICKET_NOT_FOUND", 404, "Ticket not found.")
            comments = list(
                db.scalars(
                    select(TicketComment)
                    .where(
                        TicketComment.ticket_id == ticket.id,
                        TicketComment.is_internal.is_(False),
                    )
                    .order_by(TicketComment.created_at.asc())
                )
            )
            return {
                "ok": True,
                "ticket": {
                    "id": str(ticket.id),
                    "title": ticket.title,
                    "description": ticket.description,
                    "category": ticket.category,
                    "priority": ticket.priority,
                    "status": ticket.status,
                    "due_at": sla_service.compute_due_at(
                        ticket.priority, ticket.created_at
                    ).isoformat(),
                    "is_overdue": sla_service.compute_is_overdue(
                        ticket.priority, ticket.status, ticket.created_at
                    ),
                    "public_comments": [
                        {
                            "id": str(c.id),
                            "body": c.body,
                            "created_at": c.created_at.isoformat(),
                        }
                        for c in comments
                    ],
                },
            }

    @mcp.tool(annotations=SIDE_EFFECT_ANNOTATIONS)
    def post_public_ticket_reply(
        ticket_id: str,
        body: str,
        approval_reference: str,
    ) -> dict[str, Any]:
        """Post a public ticket comment (requires an approved workflow run UUID reference)."""
        try:
            run_uuid = uuid.UUID(approval_reference.strip())
        except ValueError:
            return _error_payload(
                "APPROVAL_REQUIRED",
                403,
                "Side-effect MCP writes require a valid approved workflow run UUID.",
            )

        try:
            ticket_uuid = uuid.UUID(ticket_id.strip())
        except ValueError:
            return _error_payload("INVALID_UUID", 422, "ticket_id must be a valid UUID.")

        cleaned_body = body.strip()
        if not cleaned_body:
            return _error_payload("VALIDATION_ERROR", 422, "Reply body cannot be blank.")

        with make_session() as db:
            approval = db.scalar(select(AgentApproval).where(AgentApproval.run_id == run_uuid))
            if approval is None or approval.decision not in {
                ApprovalDecision.APPROVED.value,
                ApprovalDecision.EDITED_APPROVED.value,
            }:
                return _error_payload(
                    "APPROVAL_REQUIRED",
                    403,
                    "No approved HITL decision exists for this approval_reference.",
                )

            run = db.get(AgentRun, run_uuid)
            reviewer = db.get(User, approval.reviewer_id)
            if run is None or reviewer is None:
                return _error_payload("APPROVAL_REQUIRED", 403, "Approval actor missing.")

            ticket = db.get(ServiceTicket, ticket_uuid)
            if ticket is None:
                return _error_payload("TICKET_NOT_FOUND", 404, "Ticket not found.")

            comment = ticket_service.add_comment(
                db,
                ticket_id=ticket.id,
                payload=TicketCommentCreate(body=cleaned_body, is_internal=False),
                current_user=reviewer,
            )
            return {
                "ok": True,
                "approval_reference": str(run_uuid),
                "comment": {
                    "id": str(comment.id),
                    "ticket_id": str(comment.ticket_id),
                    "body": comment.body,
                    "is_internal": False,
                },
            }

    return mcp
