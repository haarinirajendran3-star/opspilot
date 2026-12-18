"""add human-governed incident response workflows

Revision ID: c31d8a4f2e10
Revises: a17c9e4b6d20
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa

revision = "c31d8a4f2e10"
down_revision = "a17c9e4b6d20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "response_workflows",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("action_ids_json", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_response_workflows_owner_id", "response_workflows", ["owner_id"])
    op.create_index("ix_response_workflow_owner", "response_workflows", ["owner_id", "created_at"])
    op.create_table(
        "response_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workflow_id", sa.Integer(), sa.ForeignKey("response_workflows.id", ondelete="CASCADE"), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("actions_json", sa.Text(), nullable=False),
        sa.Column("escalation_json", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_response_runs_owner_id", "response_runs", ["owner_id"])
    op.create_index("ix_response_runs_workflow_id", "response_runs", ["workflow_id"])
    op.create_index("ix_response_runs_incident_id", "response_runs", ["incident_id"])
    op.create_index("ix_response_run_owner_incident", "response_runs", ["owner_id", "incident_id"])


def downgrade() -> None:
    op.drop_index("ix_response_run_owner_incident", table_name="response_runs")
    op.drop_index("ix_response_runs_incident_id", table_name="response_runs")
    op.drop_index("ix_response_runs_workflow_id", table_name="response_runs")
    op.drop_index("ix_response_runs_owner_id", table_name="response_runs")
    op.drop_table("response_runs")
    op.drop_index("ix_response_workflow_owner", table_name="response_workflows")
    op.drop_index("ix_response_workflows_owner_id", table_name="response_workflows")
    op.drop_table("response_workflows")
