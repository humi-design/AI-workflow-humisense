"""Layer 09 AI workforce.

Revision ID: b9c0d1e2f3a4
Revises: a8b9c0d1e2f3
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b9c0d1e2f3a4"
down_revision: str | None = "a8b9c0d1e2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_OBJECT = sa.text("(JSON_OBJECT())")
_JSON_ARRAY = sa.text("(JSON_ARRAY())")


def upgrade() -> None:
    op.add_column(
        "agent_definitions",
        sa.Column("agent_type", sa.String(80), nullable=False, server_default="general_assistant"),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("responsibilities", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("input_schema", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("output_schema", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("permission_scope", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("execution_limits", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("status", sa.String(40), nullable=False, server_default="active"),
    )
    op.add_column(
        "agent_definitions",
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )

    op.add_column("agent_runs", sa.Column("goal", sa.Text(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("understanding_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_runs",
        sa.Column("plan_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_runs",
        sa.Column("result_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_runs",
        sa.Column("verification_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_runs",
        sa.Column("authorized_permissions", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column(
        "agent_runs",
        sa.Column("risk_level", sa.String(20), nullable=False, server_default="low"),
    )
    op.add_column("agent_runs", sa.Column("idempotency_key", sa.String(255), nullable=True))
    op.add_column("agent_runs", sa.Column("escalation_task_id", sa.String(36), nullable=True))
    op.create_foreign_key(
        "fk_agent_runs_escalation_task_id_tasks",
        "agent_runs",
        "tasks",
        ["escalation_task_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_agent_runs_org_idempotency",
        "agent_runs",
        ["organization_id", "idempotency_key"],
    )

    op.add_column("agent_run_steps", sa.Column("step_key", sa.String(80), nullable=True))
    op.add_column("agent_run_steps", sa.Column("title", sa.String(255), nullable=True))
    op.add_column(
        "agent_run_steps",
        sa.Column("kind", sa.String(40), nullable=False, server_default="tool"),
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("depends_on", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("agent_run_steps", sa.Column("approval_id", sa.String(36), nullable=True))
    op.add_column(
        "agent_run_steps", sa.Column("assigned_employee_id", sa.String(36), nullable=True)
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("risk_level", sa.String(20), nullable=False, server_default="low"),
    )
    op.add_column("agent_run_steps", sa.Column("idempotency_key", sa.String(255), nullable=True))
    op.add_column(
        "agent_run_steps",
        sa.Column("attempt", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("2")),
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("evidence_json", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("verification_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "agent_run_steps",
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("agent_run_steps", sa.Column("started_at", sa.DateTime(), nullable=True))
    op.add_column("agent_run_steps", sa.Column("completed_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(
        "fk_agent_run_steps_approval_id_approvals",
        "agent_run_steps",
        "approvals",
        ["approval_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_agent_run_steps_assigned_employee_id_employees",
        "agent_run_steps",
        "employees",
        ["assigned_employee_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint(
        "uq_agent_run_steps_run_key", "agent_run_steps", ["run_id", "step_key"]
    )
    op.create_index(
        "ix_agent_run_steps_org_status",
        "agent_run_steps",
        ["organization_id", "status"],
        unique=False,
    )

    op.add_column(
        "approvals",
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column("approvals", sa.Column("parameters_hash", sa.String(64), nullable=True))
    op.add_column(
        "approvals",
        sa.Column("evidence_json", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column("approvals", sa.Column("revision_requested_at", sa.DateTime(), nullable=True))
    op.add_column("approvals", sa.Column("revision_note", sa.Text(), nullable=True))
    op.add_column("approvals", sa.Column("reassigned_to_user_id", sa.String(36), nullable=True))
    op.add_column("approvals", sa.Column("reassigned_at", sa.DateTime(), nullable=True))
    op.add_column("approvals", sa.Column("edited_by_user_id", sa.String(36), nullable=True))
    op.add_column("approvals", sa.Column("edited_at", sa.DateTime(), nullable=True))
    op.add_column("approvals", sa.Column("superseded_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(
        "fk_approvals_reassigned_to_user_id_users",
        "approvals",
        "users",
        ["reassigned_to_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_approvals_edited_by_user_id_users",
        "approvals",
        "users",
        ["edited_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_approvals_edited_by_user_id_users", "approvals", type_="foreignkey")
    op.drop_constraint("fk_approvals_reassigned_to_user_id_users", "approvals", type_="foreignkey")
    op.drop_column("approvals", "superseded_at")
    op.drop_column("approvals", "edited_at")
    op.drop_column("approvals", "edited_by_user_id")
    op.drop_column("approvals", "reassigned_at")
    op.drop_column("approvals", "reassigned_to_user_id")
    op.drop_column("approvals", "revision_note")
    op.drop_column("approvals", "revision_requested_at")
    op.drop_column("approvals", "evidence_json")
    op.drop_column("approvals", "parameters_hash")
    op.drop_column("approvals", "version")

    op.drop_index("ix_agent_run_steps_org_status", table_name="agent_run_steps")
    op.drop_constraint("uq_agent_run_steps_run_key", "agent_run_steps", type_="unique")
    op.drop_constraint(
        "fk_agent_run_steps_assigned_employee_id_employees",
        "agent_run_steps",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_agent_run_steps_approval_id_approvals",
        "agent_run_steps",
        type_="foreignkey",
    )
    op.drop_column("agent_run_steps", "completed_at")
    op.drop_column("agent_run_steps", "started_at")
    op.drop_column("agent_run_steps", "verified")
    op.drop_column("agent_run_steps", "verification_json")
    op.drop_column("agent_run_steps", "evidence_json")
    op.drop_column("agent_run_steps", "max_attempts")
    op.drop_column("agent_run_steps", "attempt")
    op.drop_column("agent_run_steps", "idempotency_key")
    op.drop_column("agent_run_steps", "risk_level")
    op.drop_column("agent_run_steps", "assigned_employee_id")
    op.drop_column("agent_run_steps", "approval_id")
    op.drop_column("agent_run_steps", "requires_approval")
    op.drop_column("agent_run_steps", "depends_on")
    op.drop_column("agent_run_steps", "kind")
    op.drop_column("agent_run_steps", "title")
    op.drop_column("agent_run_steps", "step_key")

    op.drop_constraint("uq_agent_runs_org_idempotency", "agent_runs", type_="unique")
    op.drop_constraint("fk_agent_runs_escalation_task_id_tasks", "agent_runs", type_="foreignkey")
    op.drop_column("agent_runs", "escalation_task_id")
    op.drop_column("agent_runs", "idempotency_key")
    op.drop_column("agent_runs", "risk_level")
    op.drop_column("agent_runs", "authorized_permissions")
    op.drop_column("agent_runs", "verification_json")
    op.drop_column("agent_runs", "result_json")
    op.drop_column("agent_runs", "plan_json")
    op.drop_column("agent_runs", "understanding_json")
    op.drop_column("agent_runs", "goal")

    op.drop_column("agent_definitions", "is_system")
    op.drop_column("agent_definitions", "status")
    op.drop_column("agent_definitions", "execution_limits")
    op.drop_column("agent_definitions", "permission_scope")
    op.drop_column("agent_definitions", "output_schema")
    op.drop_column("agent_definitions", "input_schema")
    op.drop_column("agent_definitions", "responsibilities")
    op.drop_column("agent_definitions", "agent_type")
