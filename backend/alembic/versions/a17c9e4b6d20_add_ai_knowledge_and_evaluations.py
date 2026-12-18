"""add tenant-scoped AI knowledge base and retrieval evaluations

Revision ID: a17c9e4b6d20
Revises: 8c4d1a7e9b20
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa

revision = "a17c9e4b6d20"
down_revision = "8c4d1a7e9b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="SET NULL")),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("tags_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "source_incident_id", name="uq_knowledge_owner_source_incident"),
    )
    op.create_index("ix_knowledge_documents_owner_id", "knowledge_documents", ["owner_id"])
    op.create_index("ix_knowledge_owner_kind", "knowledge_documents", ["owner_id", "kind"])
    op.create_table(
        "intelligence_evaluations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("query", sa.String(1000), nullable=False),
        sa.Column("relevant_document_id", sa.Integer(), sa.ForeignKey("knowledge_documents.id", ondelete="SET NULL")),
        sa.Column("retrieved_ids_json", sa.Text(), nullable=False),
        sa.Column("relevant_retrieved", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_intelligence_evaluations_owner_id", "intelligence_evaluations", ["owner_id"])
    op.create_index("ix_intel_eval_owner_created", "intelligence_evaluations", ["owner_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_intel_eval_owner_created", table_name="intelligence_evaluations")
    op.drop_index("ix_intelligence_evaluations_owner_id", table_name="intelligence_evaluations")
    op.drop_table("intelligence_evaluations")
    op.drop_index("ix_knowledge_owner_kind", table_name="knowledge_documents")
    op.drop_index("ix_knowledge_documents_owner_id", table_name="knowledge_documents")
    op.drop_table("knowledge_documents")
