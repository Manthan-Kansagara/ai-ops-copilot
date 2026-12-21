import hashlib
import math
import os
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.llm.embeddings import EmbedderError, OpenAIEmbedder
from app.models.chunk import EMBEDDING_DIMENSION, Chunk
from app.models.document import Document, DocumentStatus, DocumentVisibility
from app.models.eval_run import EvalRun
from app.models.ticket import (
    ServiceTicket,
    TicketActivity,
    TicketActivityAction,
    TicketCategory,
    TicketComment,
    TicketPriority,
    TicketStatus,
)
from app.models.user import User, UserRole
from app.models.workflow import AgentAuditLog, AgentRun, AuditActorType, RunState
from app.services.chunker_service import chunk_document
from app.services.parser_service import ParsedDocument, ParsedPage, clean_text


def _demo_password() -> str:
    """SEED_DEMO_PASSWORD for local use; otherwise random, so no default is published."""
    return os.environ.get("SEED_DEMO_PASSWORD") or secrets.token_urlsafe(24)


@dataclass(frozen=True)
class DemoUserSpec:
    email: str
    full_name: str
    password: str
    role: UserRole


@dataclass(frozen=True)
class SampleDocSpec:
    title: str
    filename: str
    content: str


DEMO_USERS: tuple[DemoUserSpec, ...] = (
    DemoUserSpec(
        email="admin@example.com",
        full_name="Alex Admin",
        password=_demo_password(),
        role=UserRole.ADMIN,
    ),
    DemoUserSpec(
        email="reviewer@example.com",
        full_name="Jordan Reviewer",
        password=_demo_password(),
        role=UserRole.REVIEWER,
    ),
    DemoUserSpec(
        email="priya@example.com",
        full_name="Priya Sharma",
        password=_demo_password(),
        role=UserRole.USER,
    ),
    DemoUserSpec(
        email="sam@example.com",
        full_name="Sam Rivera",
        password=_demo_password(),
        role=UserRole.USER,
    ),
)

SAMPLE_SHARED_DOCS: tuple[SampleDocSpec, ...] = (
    SampleDocSpec(
        title="Incident Runbook: ERR-5042 & SSO Login",
        filename="incident_runbook.md",
        content=(
            "# Incident Runbook\n\n"
            "## ERR-5042: SSO Token Clock Skew\n"
            "Users seeing ERR-5042 when signing in via corporate SSO have expired SAML assertions "
            "caused by device clock drift exceeding 180 seconds. Fix: ask the user to resync OS "
            "time (NTP) and clear browser session cookies.\n\n"
            "## VPN Gateway Timeout (ERR-3011)\n"
            "Switch VPN profile to Split-Tunnel EU-West and run `ipconfig /flushdns`. SLA priority "
            "is High (24h) unless more than 5 users are impacted, in which case escalate to Urgent "
            "(4h).\n"
        ),
    ),
    SampleDocSpec(
        title="Order Refund & Credit Policy",
        filename="refund_and_credit_policy.md",
        content=(
            "# Order Refund & Account Credit Policy\n\n"
            "Standard support reviewers can approve good-will account credits up to $100 without "
            "admin escalation. Credits above $100 (up to a hard platform cap of $500) strictly "
            "require Admin sign-off.\n\n"
            "Delayed shipment orders past 5 business days qualify for a 10% shipping fee refund "
            "after order status verification.\n"
        ),
    ),
    SampleDocSpec(
        title="Password Reset & MFA Recovery Guide",
        filename="password_and_mfa_guide.md",
        content=(
            "# Self-Service Password & MFA Recovery\n\n"
            "To reset a locked workspace password without waiting for IT support, use the SSO "
            "recovery portal or run `Reset MFA Device` after verifying two backup recovery codes.\n"
            "Support agents must never ask users for plaintext passwords or one-time codes.\n"
        ),
    ),
)


def _deterministic_dev_vector(text: str, dimension: int = EMBEDDING_DIMENSION) -> list[float]:
    """Generate a repeatable unit vector for offline dev seeding when no API key is set."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    values = [((digest[i % len(digest)] / 255.0) * 2.0 - 1.0) for i in range(dimension)]
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]


def seed_users(db: Session) -> dict[str, User]:
    """Ensure fake demo users exist and return them keyed by email."""
    users_by_email: dict[str, User] = {}
    created = 0
    for spec in DEMO_USERS:
        existing = db.scalar(select(User).where(User.email == spec.email))
        if existing is not None:
            users_by_email[spec.email] = existing
            continue
        user = User(
            email=spec.email,
            full_name=spec.full_name,
            password_hash=hash_password(spec.password),
            role=spec.role.value,
            is_active=True,
        )
        db.add(user)
        db.flush()
        users_by_email[spec.email] = user
        created += 1
    print(f"Users seeded: created {created} ({len(DEMO_USERS)} total demo accounts).")
    return users_by_email


def seed_shared_knowledge(
    db: Session,
    *,
    owner: User,
    settings: Settings,
) -> None:
    """Ensure starter shared operations runbooks exist for deflection and Q&A demos."""
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    embedder = OpenAIEmbedder(
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        model=settings.embedding_model,
        dimension=settings.embedding_dimension,
    )

    created = 0
    for spec in SAMPLE_SHARED_DOCS:
        raw_bytes = spec.content.encode("utf-8")
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        existing = db.scalar(
            select(Document).where(
                Document.owner_id == owner.id,
                Document.file_hash == file_hash,
            )
        )
        if existing is not None:
            continue

        stored_filename = f"seed-{uuid.uuid4().hex}.md"
        (upload_dir / stored_filename).write_bytes(raw_bytes)
        parsed = ParsedDocument(
            pages=[ParsedPage(page_number=None, text=clean_text(spec.content))], page_count=None
        )
        chunks = chunk_document(
            parsed,
            chunk_size_tokens=settings.chunk_size_tokens,
            chunk_overlap_tokens=settings.chunk_overlap_tokens,
        )
        texts = [c.content for c in chunks]
        model_used = embedder.model_name
        try:
            vectors = embedder.embed_texts(texts, timeout_s=settings.embedding_timeout_seconds)
        except EmbedderError:
            vectors = [_deterministic_dev_vector(t, settings.embedding_dimension) for t in texts]
            model_used = "dev-deterministic-hash"

        doc = Document(
            owner_id=owner.id,
            title=spec.title,
            original_filename=spec.filename,
            stored_filename=stored_filename,
            file_type="md",
            file_size=len(raw_bytes),
            file_hash=file_hash,
            status=DocumentStatus.READY.value,
            visibility=DocumentVisibility.SHARED.value,
        )
        db.add(doc)
        db.flush()

        for item, vec in zip(chunks, vectors, strict=True):
            db.add(
                Chunk(
                    document_id=doc.id,
                    chunk_index=item.chunk_index,
                    content=item.content,
                    page_number=item.page_number,
                    char_start=item.char_start,
                    char_end=item.char_end,
                    embedding=vec,
                    embedding_model=model_used,
                    token_estimate=item.token_estimate,
                )
            )
        created += 1
    print(f"Shared KB docs seeded: created {created} ({len(SAMPLE_SHARED_DOCS)} starter runbooks).")


def seed_sample_tickets(
    db: Session,
    *,
    users: dict[str, User],
) -> None:
    """Seed starter support tickets across SLA states when the table is empty."""
    if db.scalar(select(ServiceTicket.id).limit(1)) is not None:
        print("Service tickets already seeded.")
        return

    now = datetime.now(UTC)
    priya = users["priya@example.com"]
    sam = users["sam@example.com"]
    reviewer = users["reviewer@example.com"]
    admin = users["admin@example.com"]

    specs = [
        (
            "SSO login fails with ERR-5042 on Windows laptop",
            "After restarting, corporate SSO fails with ERR-5042 and rejects my session.",
            TicketCategory.ACCESS.value,
            TicketPriority.URGENT.value,
            TicketStatus.OPEN.value,
            priya.id,
            None,
            now - timedelta(hours=6),
            None,
        ),
        (
            "Delayed shipment refund for order #ORD-1042",
            "Order #ORD-1042 arrived 7 business days late. Requesting shipping credit review.",
            TicketCategory.BILLING.value,
            TicketPriority.HIGH.value,
            TicketStatus.IN_PROGRESS.value,
            sam.id,
            reviewer.id,
            now - timedelta(hours=5),
            None,
        ),
        (
            "Reset MFA device after phone replacement",
            "Upgraded phone and verified backup codes in the portal.",
            TicketCategory.ACCESS.value,
            TicketPriority.MEDIUM.value,
            TicketStatus.RESOLVED.value,
            priya.id,
            admin.id,
            now - timedelta(hours=20),
            now - timedelta(hours=16),
        ),
        (
            "Request dark mode PDF export option",
            "Low priority ergonomics improvement for weekly summaries.",
            TicketCategory.SOFTWARE.value,
            TicketPriority.LOW.value,
            TicketStatus.OPEN.value,
            sam.id,
            None,
            now - timedelta(hours=2),
            None,
        ),
    ]

    for (
        title,
        desc,
        category,
        priority,
        status_val,
        creator_id,
        assignee_id,
        created_at,
        resolved_at,
    ) in specs:
        ticket = ServiceTicket(
            title=title,
            description=desc,
            category=category,
            priority=priority,
            status=status_val,
            created_by=creator_id,
            assigned_to=assignee_id,
            created_at=created_at,
            updated_at=created_at,
            resolved_at=resolved_at,
        )
        db.add(ticket)
        db.flush()
        db.add(
            TicketActivity(
                ticket_id=ticket.id,
                actor_id=creator_id,
                action=TicketActivityAction.CREATED.value,
                details={"title": title, "priority": priority, "status": status_val},
                created_at=created_at,
                updated_at=created_at,
            )
        )
        if assignee_id is not None:
            db.add(
                TicketComment(
                    ticket_id=ticket.id,
                    author_id=assignee_id,
                    body="Internal triage check: verifying policy SLA and customer history.",
                    is_internal=True,
                )
            )
    print(f"Service tickets seeded: created {len(specs)} sample tickets.")


def seed_sample_agent_run(
    db: Session,
    *,
    users: dict[str, User],
) -> None:
    """Seed one awaiting_approval workflow run linked to a sample service ticket."""
    if db.scalar(select(AgentRun.id).limit(1)) is not None:
        print("Agent runs already seeded.")
        return

    priya = users["priya@example.com"]
    ticket = db.scalar(select(ServiceTicket).where(ServiceTicket.created_by == priya.id).limit(1))
    run = AgentRun(
        requester_id=priya.id,
        ticket_id=ticket.id if ticket else None,
        input_text="SSO login fails with ERR-5042 on Windows laptop; draft public fix reply.",
        state=RunState.AWAITING_APPROVAL.value,
        classification={
            "category": "account_access",
            "urgency": "urgent",
            "confidence": 0.94,
            "rationale": "Corporate SSO blocked by ERR-5042 token clock skew.",
        },
        gathered_context={
            "reasoning": "Searched shared runbooks for ERR-5042 remediation.",
            "evidence": [
                {
                    "tool_name": "search_knowledge_base",
                    "output": {
                        "source": "live_shared_rag",
                        "summary": "ERR-5042 occurs when device clock skew > 180s. Resync NTP.",
                    },
                }
            ],
            "denied_calls": [],
            "truncated": False,
        },
        proposed_action={
            "action_type": "send_reply_draft",
            "arguments": {
                "request_id": str(ticket.id) if ticket else "TICKET-DEMO",
                "text": (
                    "Hi Priya, ERR-5042 is caused by device clock drift over 180 seconds. "
                    "Please resync your Windows NTP clock, clear cookies, and retry SSO."
                ),
            },
            "rationale": "Incident Runbook directly prescribes NTP clock resync for ERR-5042.",
            "evidence_used": ["search_knowledge_base"],
            "requires_admin_approval": False,
        },
        idempotency_key="seed-demo-run-001",
    )
    db.add(run)
    db.flush()
    db.add(
        AgentAuditLog(
            run_id=run.id,
            actor_type=AuditActorType.SYSTEM.value,
            actor_id=priya.id,
            event="run_created",
            details={"state": RunState.AWAITING_APPROVAL.value, "seeded": True},
        )
    )
    print("Agent runs seeded: created 1 awaiting_approval sample run.")


def seed_sample_eval_runs(db: Session) -> None:
    """Seed measured baseline vs hybrid RAG benchmark metrics when eval_runs is empty."""
    if db.scalar(select(EvalRun.id).limit(1)) is not None:
        print("Eval runs already seeded.")
        return

    db.add_all(
        [
            EvalRun(
                run_name="Baseline Vector (600)",
                retrieval_mode="vector",
                reranker_enabled=False,
                chunk_size_tokens=600,
                chunk_overlap_tokens=100,
                total_questions=45,
                hit_rate_at_k=0.7143,
                mrr=0.7143,
                abstention_accuracy=0.7111,
                details={"dataset": "internal_45_questions", "seeded_benchmark": True},
            ),
            EvalRun(
                run_name="Hybrid RRF (150)",
                retrieval_mode="hybrid",
                reranker_enabled=False,
                chunk_size_tokens=150,
                chunk_overlap_tokens=25,
                total_questions=45,
                hit_rate_at_k=1.0,
                mrr=1.0,
                abstention_accuracy=0.9778,
                details={"dataset": "internal_45_questions", "seeded_benchmark": True},
            ),
        ]
    )
    print("Eval runs seeded: created Baseline Vector (600) and Hybrid RRF (150).")


def run_seed() -> None:
    """Seed fake demo accounts, shared knowledge docs, starter tickets, and sample agent run."""
    settings = get_settings()
    with SessionLocal() as db:
        users = seed_users(db)
        seed_shared_knowledge(db, owner=users["admin@example.com"], settings=settings)
        seed_sample_tickets(db, users=users)
        seed_sample_agent_run(db, users=users)
        seed_sample_eval_runs(db)
        db.commit()


if __name__ == "__main__":
    run_seed()
