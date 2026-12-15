"""Add service_tickets, ticket_comments, and ticket_activity tables.

Revision ID: 0003_service_tickets_sla
Revises: 0002_rag_knowledge_base
Create Date: 2026-12-15 01:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_service_tickets_sla"
down_revision: str | Sequence[str] | None = "0002_rag_knowledge_base"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "service_tickets",
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=20), server_default="medium", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="open", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("assigned_to", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("char_length(title) >= 3", name="ck_service_tickets_title_min_length"),
        sa.CheckConstraint(
            "char_length(description) >= 1 AND char_length(description) <= 5000",
            name="ck_service_tickets_description_length",
        ),
        sa.CheckConstraint(
            "category IN ('hardware', 'software', 'access', 'network', 'billing', 'other')",
            name="ck_service_tickets_category",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_service_tickets_priority",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'resolved', 'closed')",
            name="ck_service_tickets_status",
        ),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_service_tickets_assigned_to", "service_tickets", ["assigned_to"])
    op.create_index("ix_service_tickets_created_at", "service_tickets", ["created_at"])
    op.create_index("ix_service_tickets_created_by", "service_tickets", ["created_by"])
    op.create_index("ix_service_tickets_status", "service_tickets", ["status"])
    op.create_index(
        "ix_service_tickets_title_trgm",
        "service_tickets",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_service_tickets_description_trgm",
        "service_tickets",
        ["description"],
        postgresql_using="gin",
        postgresql_ops={"description": "gin_trgm_ops"},
    )

    op.create_table(
        "ticket_comments",
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_internal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(body) >= 1 AND char_length(body) <= 2000",
            name="ck_ticket_comments_body_length",
        ),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ticket_id"], ["service_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ticket_comments_ticket_id", "ticket_comments", ["ticket_id"])
    op.create_index(
        "ix_ticket_comments_ticket_id_created_at",
        "ticket_comments",
        ["ticket_id", "created_at"],
    )

    op.create_table(
        "ticket_activity",
        sa.Column("ticket_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('created', 'status_changed', 'assigned', "
            "'commented', 'priority_changed', 'category_changed')",
            name="ck_ticket_activity_action",
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ticket_id"], ["service_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ticket_activity_ticket_id", "ticket_activity", ["ticket_id"])
    op.create_index(
        "ix_ticket_activity_ticket_id_created_at",
        "ticket_activity",
        ["ticket_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_ticket_activity_ticket_id_created_at", table_name="ticket_activity")
    op.drop_index("ix_ticket_activity_ticket_id", table_name="ticket_activity")
    op.drop_table("ticket_activity")
    op.drop_index("ix_ticket_comments_ticket_id_created_at", table_name="ticket_comments")
    op.drop_index("ix_ticket_comments_ticket_id", table_name="ticket_comments")
    op.drop_table("ticket_comments")
    op.drop_index("ix_service_tickets_description_trgm", table_name="service_tickets")
    op.drop_index("ix_service_tickets_title_trgm", table_name="service_tickets")
    op.drop_index("ix_service_tickets_status", table_name="service_tickets")
    op.drop_index("ix_service_tickets_created_by", table_name="service_tickets")
    op.drop_index("ix_service_tickets_created_at", table_name="service_tickets")
    op.drop_index("ix_service_tickets_assigned_to", table_name="service_tickets")
    op.drop_table("service_tickets")
