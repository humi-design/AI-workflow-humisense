"""Layer 11 multi-provider LLM gateway.

Revision ID: c1d2e3f4a5b6
Revises: b9c0d1e2f3a4
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c1d2e3f4a5b6"
down_revision: str | None = "b9c0d1e2f3a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_OBJECT = sa.text("(JSON_OBJECT())")
_JSON_ARRAY = sa.text("(JSON_ARRAY())")


def upgrade() -> None:
    op.add_column(
        "llm_provider_configs",
        sa.Column("allowed_models", sa.JSON(), nullable=False, server_default=_JSON_ARRAY),
    )
    op.add_column(
        "llm_provider_configs", sa.Column("max_output_tokens", sa.Integer(), nullable=True)
    )
    op.add_column("llm_provider_configs", sa.Column("temperature", sa.Float(), nullable=True))
    op.add_column("llm_provider_configs", sa.Column("timeout_seconds", sa.Float(), nullable=True))
    op.add_column(
        "llm_provider_configs",
        sa.Column("retry_policy", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "llm_provider_configs", sa.Column("api_key_rotated_at", sa.DateTime(), nullable=True)
    )
    op.add_column(
        "llm_provider_configs",
        sa.Column(
            "consecutive_failures", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.add_column(
        "llm_provider_configs", sa.Column("circuit_open_until", sa.DateTime(), nullable=True)
    )
    op.add_column(
        "llm_provider_configs", sa.Column("last_success_at", sa.DateTime(), nullable=True)
    )

    op.add_column("llm_usage_events", sa.Column("error_category", sa.String(80), nullable=True))
    op.add_column("llm_usage_events", sa.Column("user_id", sa.String(36), nullable=True))
    op.add_column(
        "llm_usage_events",
        sa.Column("request_type", sa.String(80), nullable=False, server_default="completion"),
    )
    op.add_column(
        "llm_usage_events",
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "llm_usage_events",
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column(
        "llm_usage_events", sa.Column("fallback_from_provider", sa.String(40), nullable=True)
    )
    op.add_column("llm_usage_events", sa.Column("fallback_reason", sa.String(255), nullable=True))
    op.add_column(
        "llm_usage_events",
        sa.Column("provider_changed", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )

    op.create_table(
        "llm_routing_policies",
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("operation_type", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("fallback_chain", sa.JSON(), nullable=False),
        sa.Column("allow_fallback", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("sensitive", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=True),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("timeout_seconds", sa.Float(), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_llm_routing_policies_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_llm_routing_policies_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_routing_policies")),
        sa.UniqueConstraint(
            "organization_id", "operation_type", name="uq_llm_routing_org_operation"
        ),
    )
    op.create_index(
        op.f("ix_llm_routing_policies_organization_id"),
        "llm_routing_policies",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_llm_routing_org_enabled",
        "llm_routing_policies",
        ["organization_id", "enabled"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("llm_routing_policies")

    op.drop_column("llm_usage_events", "provider_changed")
    op.drop_column("llm_usage_events", "fallback_reason")
    op.drop_column("llm_usage_events", "fallback_from_provider")
    op.drop_column("llm_usage_events", "attempt_count")
    op.drop_column("llm_usage_events", "duration_ms")
    op.drop_column("llm_usage_events", "request_type")
    op.drop_column("llm_usage_events", "user_id")
    op.drop_column("llm_usage_events", "error_category")

    op.drop_column("llm_provider_configs", "last_success_at")
    op.drop_column("llm_provider_configs", "circuit_open_until")
    op.drop_column("llm_provider_configs", "consecutive_failures")
    op.drop_column("llm_provider_configs", "api_key_rotated_at")
    op.drop_column("llm_provider_configs", "retry_policy")
    op.drop_column("llm_provider_configs", "timeout_seconds")
    op.drop_column("llm_provider_configs", "temperature")
    op.drop_column("llm_provider_configs", "max_output_tokens")
    op.drop_column("llm_provider_configs", "allowed_models")
