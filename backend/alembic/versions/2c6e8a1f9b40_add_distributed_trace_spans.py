"""add distributed trace spans"""
from alembic import op
import sqlalchemy as sa

revision = "2c6e8a1f9b40"
down_revision = "7a2d91c4e6f0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trace_spans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="SET NULL")),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="SET NULL")),
        sa.Column("trace_id", sa.String(32), nullable=False),
        sa.Column("span_id", sa.String(16), nullable=False),
        sa.Column("parent_span_id", sa.String(16)),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attributes_json", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "trace_id", "span_id", name="uq_trace_owner_trace_span"),
    )
    op.create_index("ix_trace_spans_owner_id", "trace_spans", ["owner_id"])
    op.create_index("ix_trace_spans_application_id", "trace_spans", ["application_id"])
    op.create_index("ix_trace_owner_trace_start", "trace_spans", ["owner_id", "trace_id", "start_time"])
    op.create_index("ix_trace_owner_service_start", "trace_spans", ["owner_id", "service_id", "start_time"])
    op.create_index("ix_trace_owner_incident", "trace_spans", ["owner_id", "incident_id"])


def downgrade() -> None:
    for name in ("ix_trace_owner_incident", "ix_trace_owner_service_start", "ix_trace_owner_trace_start", "ix_trace_spans_application_id", "ix_trace_spans_owner_id"):
        op.drop_index(name, table_name="trace_spans")
    op.drop_table("trace_spans")
