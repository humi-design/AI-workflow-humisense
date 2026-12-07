"""Layer 07 Industrial Copilot.

Revision ID: f3c4d5e6a7b8
Revises: e2b3c4d5e6f7
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f3c4d5e6a7b8"
down_revision: str | None = "e2b3c4d5e6f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_OBJECT = sa.text("(JSON_OBJECT())")
_JSON_ARRAY = sa.text("(JSON_ARRAY())")


def upgrade() -> None:
    op.create_table(
        "copilot_investigations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("conversation_id", sa.String(36), nullable=True),
        sa.Column("message_id", sa.String(36), nullable=True),
        sa.Column("asset_id", sa.String(36), nullable=True),
        sa.Column("production_line_id", sa.String(36), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(80), nullable=False, server_default="general"),
        sa.Column("status", sa.String(40), nullable=False, server_default="completed"),
        sa.Column("time_start", sa.DateTime(), nullable=True),
        sa.Column("time_end", sa.DateTime(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("observed_facts", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("calculations", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column("ml_findings", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("hypotheses", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("unknowns", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("limitations", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("recommended_checks", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("source_references", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("suggested_action", sa.JSON(), nullable=True),
        sa.Column("confidence", sa.String(20), nullable=True),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("model_provider", sa.String(40), nullable=True),
        sa.Column("model_name", sa.String(160), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["asset_id"], ["machines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["production_line_id"], ["production_lines.id"], ondelete="SET NULL"
        ),
    )
    op.create_index(
        "ix_copilot_investigations_organization_id", "copilot_investigations", ["organization_id"]
    )
    op.create_index(
        "ix_copilot_inv_org_user_created",
        "copilot_investigations",
        ["organization_id", "user_id", "created_at"],
    )
    op.create_index(
        "ix_copilot_inv_org_asset_created",
        "copilot_investigations",
        ["organization_id", "asset_id", "created_at"],
    )
    op.create_index(
        "ix_copilot_inv_org_conversation",
        "copilot_investigations",
        ["organization_id", "conversation_id"],
    )

    op.create_table(
        "copilot_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("investigation_id", sa.String(36), nullable=False),
        sa.Column("evidence_id", sa.String(120), nullable=False),
        sa.Column("source_type", sa.String(60), nullable=False),
        sa.Column("source_id", sa.String(255), nullable=True),
        sa.Column("asset_id", sa.String(36), nullable=True),
        sa.Column("tag_id", sa.String(36), nullable=True),
        sa.Column("timestamp", sa.DateTime(), nullable=True),
        sa.Column("observed_value", sa.Float(), nullable=True),
        sa.Column("observed_text", sa.Text(), nullable=True),
        sa.Column("unit", sa.String(40), nullable=True),
        sa.Column("quality", sa.String(40), nullable=True),
        sa.Column("evidence_category", sa.String(60), nullable=False),
        sa.Column("retrieval_timestamp", sa.DateTime(), nullable=False),
        sa.Column("provenance_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column("details_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["copilot_investigations.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_copilot_evidence_organization_id", "copilot_evidence", ["organization_id"])
    op.create_index(
        "ix_copilot_evidence_org_investigation",
        "copilot_evidence",
        ["organization_id", "investigation_id"],
    )
    op.create_index(
        "ix_copilot_evidence_org_source", "copilot_evidence", ["organization_id", "source_type"]
    )
    op.create_index("ix_copilot_evidence_evidence_id", "copilot_evidence", ["evidence_id"])

    op.create_table(
        "copilot_recommendations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("investigation_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
        sa.Column("priority", sa.String(20), nullable=False, server_default="normal"),
        sa.Column("confidence_note", sa.Text(), nullable=False),
        sa.Column("required_permission", sa.String(80), nullable=True),
        sa.Column("suggested_owner", sa.String(160), nullable=True),
        sa.Column("approval_required", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(30), nullable=False, server_default="proposed"),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["copilot_investigations.id"], ondelete="CASCADE"
        ),
    )
    op.create_index(
        "ix_copilot_recommendations_organization_id", "copilot_recommendations", ["organization_id"]
    )
    op.create_index(
        "ix_copilot_rec_org_investigation",
        "copilot_recommendations",
        ["organization_id", "investigation_id"],
    )
    op.create_index(
        "ix_copilot_rec_org_status", "copilot_recommendations", ["organization_id", "status"]
    )

    op.create_table(
        "copilot_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("conversation_id", sa.String(36), nullable=True),
        sa.Column("investigation_id", sa.String(36), nullable=True),
        sa.Column("created_by_user_id", sa.String(36), nullable=False),
        sa.Column("action_type", sa.String(60), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column("status", sa.String(40), nullable=False, server_default="draft"),
        sa.Column("priority", sa.String(20), nullable=False, server_default="normal"),
        sa.Column("assigned_to_user_id", sa.String(36), nullable=True),
        sa.Column("assigned_team", sa.String(160), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("task_id", sa.String(36), nullable=True),
        sa.Column("approval_id", sa.String(36), nullable=True),
        sa.Column("approved_by_user_id", sa.String(36), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("rejected_at", sa.DateTime(), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("execution_result", sa.JSON(), nullable=True),
        sa.Column("executed_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["copilot_investigations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_to_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approval_id"], ["approvals.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_copilot_actions_organization_id", "copilot_actions", ["organization_id"])
    op.create_index(
        "ix_copilot_actions_org_status", "copilot_actions", ["organization_id", "status"]
    )
    op.create_index(
        "ix_copilot_actions_org_created", "copilot_actions", ["organization_id", "created_at"]
    )
    op.create_index(
        "ix_copilot_actions_org_conversation",
        "copilot_actions",
        ["organization_id", "conversation_id"],
    )
    op.create_index(
        "ix_copilot_actions_org_approval",
        "copilot_actions",
        ["organization_id", "approval_id"],
    )

    op.create_table(
        "copilot_knowledge_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("document_id", sa.String(36), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=True),
        sa.Column("document_kind", sa.String(60), nullable=False, server_default="manual"),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.Column(
            "updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["machines.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_copilot_knowledge_links_organization_id", "copilot_knowledge_links", ["organization_id"]
    )
    op.create_index(
        "ix_copilot_knowledge_org_document",
        "copilot_knowledge_links",
        ["organization_id", "document_id"],
    )
    op.create_index(
        "ix_copilot_knowledge_org_asset", "copilot_knowledge_links", ["organization_id", "asset_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_copilot_knowledge_links_organization_id", table_name="copilot_knowledge_links"
    )
    op.drop_index("ix_copilot_knowledge_org_asset", table_name="copilot_knowledge_links")
    op.drop_index("ix_copilot_knowledge_org_document", table_name="copilot_knowledge_links")
    op.drop_table("copilot_knowledge_links")

    op.drop_index("ix_copilot_actions_organization_id", table_name="copilot_actions")
    op.drop_index("ix_copilot_actions_org_approval", table_name="copilot_actions")
    op.drop_index("ix_copilot_actions_org_conversation", table_name="copilot_actions")
    op.drop_index("ix_copilot_actions_org_created", table_name="copilot_actions")
    op.drop_index("ix_copilot_actions_org_status", table_name="copilot_actions")
    op.drop_table("copilot_actions")

    op.drop_index(
        "ix_copilot_recommendations_organization_id", table_name="copilot_recommendations"
    )
    op.drop_index("ix_copilot_rec_org_status", table_name="copilot_recommendations")
    op.drop_index("ix_copilot_rec_org_investigation", table_name="copilot_recommendations")
    op.drop_table("copilot_recommendations")

    op.drop_index("ix_copilot_evidence_organization_id", table_name="copilot_evidence")
    op.drop_index("ix_copilot_evidence_evidence_id", table_name="copilot_evidence")
    op.drop_index("ix_copilot_evidence_org_source", table_name="copilot_evidence")
    op.drop_index("ix_copilot_evidence_org_investigation", table_name="copilot_evidence")
    op.drop_table("copilot_evidence")

    op.drop_index("ix_copilot_investigations_organization_id", table_name="copilot_investigations")
    op.drop_index("ix_copilot_inv_org_conversation", table_name="copilot_investigations")
    op.drop_index("ix_copilot_inv_org_asset_created", table_name="copilot_investigations")
    op.drop_index("ix_copilot_inv_org_user_created", table_name="copilot_investigations")
    op.drop_table("copilot_investigations")
