"""add structured log ingestion and incident correlation"""
from alembic import op
import sqlalchemy as sa

revision = "7a2d91c4e6f0"
down_revision = "4f91c2d8a6b1"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "log_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="SET NULL")),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="SET NULL")),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("logger", sa.String(160)),
        sa.Column("trace_id", sa.String(128)),
        sa.Column("request_id", sa.String(128)),
        sa.Column("fingerprint", sa.String(160)),
        sa.Column("attributes_json", sa.Text()),
        sa.Column("classification", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "fingerprint", name="uq_log_owner_fingerprint"),
    )
    for name, cols in {
        "ix_log_entries_owner_id": ["owner_id"],
        "ix_log_entries_application_id": ["application_id"],
        "ix_log_owner_service_time": ["owner_id", "service_id", "timestamp"],
        "ix_log_owner_incident": ["owner_id", "incident_id"],
        "ix_log_owner_trace": ["owner_id", "trace_id"],
    }.items():
        op.create_index(name, "log_entries", cols)

def downgrade() -> None:
    for name in ("ix_log_owner_trace", "ix_log_owner_incident", "ix_log_owner_service_time", "ix_log_entries_application_id", "ix_log_entries_owner_id"):
        op.drop_index(name, table_name="log_entries")
    op.drop_table("log_entries")
