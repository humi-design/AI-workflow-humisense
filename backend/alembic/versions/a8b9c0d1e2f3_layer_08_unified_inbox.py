"""Layer 08 Unified Inbox.

Revision ID: a8b9c0d1e2f3
Revises: f3c4d5e6a7b8
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a8b9c0d1e2f3"
down_revision: str | None = "f3c4d5e6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_OBJECT = sa.text("(JSON_OBJECT())")


def upgrade() -> None:
    op.add_column("work_items", sa.Column("created_by_user_id", sa.String(36), nullable=True))
    op.add_column("work_items", sa.Column("resolved_at", sa.DateTime(), nullable=True))
    op.add_column("work_items", sa.Column("resolved_by_user_id", sa.String(36), nullable=True))
    op.create_foreign_key(
        "fk_work_items_created_by_user_id_users",
        "work_items",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_work_items_resolved_by_user_id_users",
        "work_items",
        "users",
        ["resolved_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column("anomalies", sa.Column("assigned_employee_id", sa.String(36), nullable=True))
    op.add_column(
        "anomalies",
        sa.Column(
            "priority",
            sa.Enum("low", "normal", "high", "urgent", name="workitempriority"),
            nullable=False,
            server_default="normal",
        ),
    )
    op.create_foreign_key(
        "fk_anomalies_assigned_employee_id_employees",
        "anomalies",
        "employees",
        ["assigned_employee_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_anomalies_org_assignee",
        "anomalies",
        ["organization_id", "assigned_employee_id"],
    )

    op.create_table(
        "inbox_comments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("item_type", sa.String(40), nullable=False),
        sa.Column("item_id", sa.String(36), nullable=False),
        sa.Column("author_user_id", sa.String(36), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_inbox_comments_organization_id", "inbox_comments", ["organization_id"])
    op.create_index(
        "ix_inbox_comments_org_item",
        "inbox_comments",
        ["organization_id", "item_type", "item_id"],
    )
    op.create_index(
        "ix_inbox_comments_item_created",
        "inbox_comments",
        ["item_type", "item_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("inbox_comments")

    op.drop_index("ix_anomalies_org_assignee", table_name="anomalies")
    op.drop_constraint(
        "fk_anomalies_assigned_employee_id_employees", "anomalies", type_="foreignkey"
    )
    op.drop_column("anomalies", "priority")
    op.drop_column("anomalies", "assigned_employee_id")

    op.drop_constraint("fk_work_items_resolved_by_user_id_users", "work_items", type_="foreignkey")
    op.drop_constraint("fk_work_items_created_by_user_id_users", "work_items", type_="foreignkey")
    op.drop_column("work_items", "resolved_by_user_id")
    op.drop_column("work_items", "resolved_at")
    op.drop_column("work_items", "created_by_user_id")
