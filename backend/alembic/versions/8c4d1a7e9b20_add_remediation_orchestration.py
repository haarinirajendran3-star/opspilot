"""add remediation plans and execution history

Revision ID: 8c4d1a7e9b20
Revises: 6b8d2e4a1c90
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa

revision = "8c4d1a7e9b20"
down_revision = "6b8d2e4a1c90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "remediation_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("steps_json", sa.Text(), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("approved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_remediation_plans_owner_id", "remediation_plans", ["owner_id"])
    op.create_index("ix_remediation_plans_incident_id", "remediation_plans", ["incident_id"])
    op.create_index("ix_remediation_owner_incident", "remediation_plans", ["owner_id", "incident_id"])
    op.create_table(
        "remediation_executions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("remediation_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_remediation_executions_plan_id", "remediation_executions", ["plan_id"])
    op.create_index("ix_remediation_execution_plan", "remediation_executions", ["plan_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_remediation_execution_plan", table_name="remediation_executions")
    op.drop_index("ix_remediation_executions_plan_id", table_name="remediation_executions")
    op.drop_table("remediation_executions")
    op.drop_index("ix_remediation_owner_incident", table_name="remediation_plans")
    op.drop_index("ix_remediation_plans_incident_id", table_name="remediation_plans")
    op.drop_index("ix_remediation_plans_owner_id", table_name="remediation_plans")
    op.drop_table("remediation_plans")
