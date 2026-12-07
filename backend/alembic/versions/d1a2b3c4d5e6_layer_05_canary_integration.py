"""Layer 05 Canary historian integration.

Revision ID: d1a2b3c4d5e6
Revises: ca893d55544a
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d1a2b3c4d5e6"
down_revision: str | None = "ca893d55544a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sensor_readings",
        sa.Column("source", sa.String(80), nullable=False, server_default="manual"),
    )
    op.add_column("sensor_readings", sa.Column("source_reading_id", sa.String(255), nullable=True))
    op.add_column(
        "sensor_readings",
        sa.Column("source_timestamp_text", sa.String(80), nullable=True),
    )
    op.add_column("sensor_readings", sa.Column("source_quality_code", sa.Integer(), nullable=True))
    op.add_column(
        "sensor_readings",
        sa.Column("source_quality_description", sa.String(160), nullable=True),
    )
    op.add_column(
        "sensor_readings",
        sa.Column("source_quality_category", sa.String(40), nullable=True),
    )
    op.add_column(
        "sensor_readings",
        sa.Column("data_origin", sa.String(20), nullable=False, server_default="REAL"),
    )
    op.add_column(
        "sensor_readings",
        sa.Column("is_aggregate", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("sensor_readings", sa.Column("aggregate_name", sa.String(80), nullable=True))
    op.add_column("sensor_readings", sa.Column("aggregate_interval", sa.String(40), nullable=True))
    op.create_unique_constraint(
        "uq_sensor_readings_org_tag_source_reading",
        "sensor_readings",
        ["organization_id", "tag_id", "source", "source_reading_id"],
    )
    op.create_index(
        "ix_sensor_readings_org_source",
        "sensor_readings",
        ["organization_id", "source"],
    )

    op.create_table(
        "canary_tags",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("connector_id", sa.String(36), nullable=False),
        sa.Column("source_tag_id", sa.String(500), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("path", sa.String(1000), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("data_type", sa.String(40), nullable=True),
        sa.Column("engineering_unit", sa.String(80), nullable=True),
        sa.Column("node_path", sa.String(1000), nullable=True),
        sa.Column("asset_type", sa.String(160), nullable=True),
        sa.Column("asset_instance", sa.String(500), nullable=True),
        sa.Column("properties", sa.JSON(), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("production_line_id", sa.String(36), nullable=True),
        sa.Column("mapping_source", sa.String(40), nullable=True),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("expected_interval_seconds", sa.Integer(), nullable=True),
        sa.Column("delayed_after_seconds", sa.Integer(), nullable=True),
        sa.Column("stale_after_seconds", sa.Integer(), nullable=True),
        sa.Column("last_discovered_at", sa.DateTime(), nullable=True),
        sa.Column("last_source_at", sa.DateTime(), nullable=True),
        sa.Column("last_ingested_at", sa.DateTime(), nullable=True),
        sa.Column("last_quality_code", sa.Integer(), nullable=True),
        sa.Column("last_quality_description", sa.String(160), nullable=True),
        sa.Column("last_quality_category", sa.String(40), nullable=True),
        sa.Column("last_freshness", sa.String(40), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connector_id"], ["connectors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["production_line_id"], ["production_lines.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "organization_id",
            "connector_id",
            "source_tag_id",
            name="uq_canary_tags_org_connector_source",
        ),
    )
    op.create_index(
        "ix_canary_tags_org_connector_selected",
        "canary_tags",
        ["organization_id", "connector_id", "is_selected"],
    )
    op.create_index("ix_canary_tags_org_machine", "canary_tags", ["organization_id", "machine_id"])
    op.create_index("ix_canary_tags_organization_id", "canary_tags", ["organization_id"])
    op.create_index("ix_canary_tags_connector_id", "canary_tags", ["connector_id"])

    op.create_table(
        "canary_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("connector_id", sa.String(36), nullable=False),
        sa.Column("view_name", sa.String(120), nullable=False),
        sa.Column("asset_type", sa.String(100), nullable=False),
        sa.Column("parent_type", sa.String(160), nullable=True),
        sa.Column("instance_path", sa.String(400), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("production_line_id", sa.String(36), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connector_id"], ["connectors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["production_line_id"], ["production_lines.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "organization_id",
            "connector_id",
            "view_name",
            "asset_type",
            "instance_path",
            name="uq_canary_assets_org_connector_instance",
        ),
    )
    op.create_index(
        "ix_canary_assets_org_connector_type",
        "canary_assets",
        ["organization_id", "connector_id", "asset_type"],
    )
    op.create_index("ix_canary_assets_organization_id", "canary_assets", ["organization_id"])
    op.create_index("ix_canary_assets_connector_id", "canary_assets", ["connector_id"])

    op.create_table(
        "canary_sync_states",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("connector_id", sa.String(36), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("live_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(40), nullable=False, server_default="idle"),
        sa.Column(
            "historical_window_hours", sa.Integer(), nullable=False, server_default=sa.text("24")
        ),
        sa.Column(
            "live_interval_seconds", sa.Integer(), nullable=False, server_default=sa.text("15")
        ),
        sa.Column("checkpoint", sa.JSON(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_error_at", sa.DateTime(), nullable=True),
        sa.Column("lock_token", sa.String(80), nullable=True),
        sa.Column("lock_expires_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_id", sa.String(36), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connector_id"], ["connectors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["last_run_id"], ["connector_runs.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("organization_id", "connector_id", name="uq_canary_sync_org_connector"),
    )
    op.create_index(
        "ix_canary_sync_states_organization_id", "canary_sync_states", ["organization_id"]
    )
    op.create_index("ix_canary_sync_states_connector_id", "canary_sync_states", ["connector_id"])

    op.create_table(
        "canary_health_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("connector_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("authenticated", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("views_reachable", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("licensed", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("error_category", sa.String(60), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connector_id"], ["connectors.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_canary_health_org_connector_checked",
        "canary_health_records",
        ["organization_id", "connector_id", "checked_at"],
    )
    op.create_index(
        "ix_canary_health_records_organization_id", "canary_health_records", ["organization_id"]
    )
    op.create_index(
        "ix_canary_health_records_connector_id", "canary_health_records", ["connector_id"]
    )

    op.create_table(
        "canary_live_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("connector_id", sa.String(36), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False, server_default="AllValues"),
        sa.Column("token_encrypted", sa.Text(), nullable=False),
        sa.Column("continuation", sa.JSON(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connector_id"], ["connectors.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("organization_id", "connector_id", name="uq_canary_live_org_connector"),
    )
    op.create_index(
        "ix_canary_live_sessions_organization_id", "canary_live_sessions", ["organization_id"]
    )
    op.create_index(
        "ix_canary_live_sessions_connector_id", "canary_live_sessions", ["connector_id"]
    )

    op.create_table(
        "canary_mapping_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("connector_id", sa.String(36), nullable=False),
        sa.Column("canary_tag_id", sa.String(36), nullable=False),
        sa.Column("previous_machine_id", sa.String(36), nullable=True),
        sa.Column("new_machine_id", sa.String(36), nullable=True),
        sa.Column("previous_line_id", sa.String(36), nullable=True),
        sa.Column("new_line_id", sa.String(36), nullable=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("actor_user_id", sa.String(36), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["connector_id"], ["connectors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["canary_tag_id"], ["canary_tags.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_canary_mapping_org_tag_created",
        "canary_mapping_events",
        ["organization_id", "canary_tag_id", "created_at"],
    )
    op.create_index(
        "ix_canary_mapping_events_organization_id", "canary_mapping_events", ["organization_id"]
    )
    op.create_index(
        "ix_canary_mapping_events_connector_id", "canary_mapping_events", ["connector_id"]
    )
    op.create_index(
        "ix_canary_mapping_events_canary_tag_id", "canary_mapping_events", ["canary_tag_id"]
    )


def downgrade() -> None:
    op.drop_table("canary_mapping_events")
    op.drop_table("canary_live_sessions")
    op.drop_table("canary_health_records")
    op.drop_table("canary_sync_states")
    op.drop_table("canary_assets")
    op.drop_table("canary_tags")
    op.drop_index("ix_sensor_readings_org_source", table_name="sensor_readings")
    op.drop_constraint(
        "uq_sensor_readings_org_tag_source_reading",
        "sensor_readings",
        type_="unique",
    )
    for column in (
        "aggregate_interval",
        "aggregate_name",
        "is_aggregate",
        "data_origin",
        "source_quality_category",
        "source_quality_description",
        "source_quality_code",
        "source_timestamp_text",
        "source_reading_id",
        "source",
    ):
        op.drop_column("sensor_readings", column)
