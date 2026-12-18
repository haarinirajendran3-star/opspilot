"""add SLO measurements and service dependency graph"""
from alembic import op
import sqlalchemy as sa

revision = "4f91c2d8a6b1"
down_revision = "9dafb30d94c0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_level_objectives",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_availability", sa.Float(), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("latency_threshold_ms", sa.Float(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "service_id", "name", name="uq_slo_owner_service_name"),
    )
    for col in ("application_id", "service_id", "owner_id"):
        op.create_index(f"ix_service_level_objectives_{col}", "service_level_objectives", [col])
    op.create_table(
        "slo_measurements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slo_id", sa.Integer(), sa.ForeignKey("service_level_objectives.id", ondelete="CASCADE"), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_slo_measurements_slo_recorded", "slo_measurements", ["slo_id", "recorded_at"])
    op.create_table(
        "service_dependencies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("upstream_service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("downstream_service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("upstream_service_id", "downstream_service_id", name="uq_service_dependency_edge"),
    )
    op.create_index("ix_service_dependencies_application_id", "service_dependencies", ["application_id"])
    op.create_index("ix_service_dependencies_owner_id", "service_dependencies", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_service_dependencies_owner_id", table_name="service_dependencies")
    op.drop_index("ix_service_dependencies_application_id", table_name="service_dependencies")
    op.drop_table("service_dependencies")
    op.drop_index("ix_slo_measurements_slo_recorded", table_name="slo_measurements")
    op.drop_table("slo_measurements")
    for col in ("owner_id", "service_id", "application_id"):
        op.drop_index(f"ix_service_level_objectives_{col}", table_name="service_level_objectives")
    op.drop_table("service_level_objectives")
