"""Layer 06 ML intelligence engine.

Revision ID: e2b3c4d5e6f7
Revises: d1a2b3c4d5e6
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e2b3c4d5e6f7"
down_revision: str | None = "d1a2b3c4d5e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON_OBJECT = sa.text("(JSON_OBJECT())")


def upgrade() -> None:
    op.add_column("ml_models", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "ml_models",
        sa.Column("scope_type", sa.String(40), nullable=False, server_default="tag"),
    )
    op.add_column("ml_models", sa.Column("machine_id", sa.String(36), nullable=True))
    op.add_column("ml_models", sa.Column("tag_id", sa.String(36), nullable=True))
    op.add_column("ml_models", sa.Column("production_line_id", sa.String(36), nullable=True))
    op.add_column(
        "ml_models",
        sa.Column("input_schema_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column(
        "ml_models",
        sa.Column("output_schema_json", sa.JSON(), nullable=False, server_default=_JSON_OBJECT),
    )
    op.add_column("ml_models", sa.Column("artifact_path", sa.String(500), nullable=True))
    op.add_column("ml_models", sa.Column("artifact_checksum_sha256", sa.String(64), nullable=True))
    op.add_column(
        "ml_models",
        sa.Column("data_is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("ml_models", sa.Column("trained_by_user_id", sa.String(36), nullable=True))
    op.add_column("ml_models", sa.Column("training_job_id", sa.String(36), nullable=True))
    op.add_column(
        "ml_models",
        sa.Column(
            "reference_distribution_json",
            sa.JSON(),
            nullable=False,
            server_default=_JSON_OBJECT,
        ),
    )
    op.add_column("ml_models", sa.Column("retired_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(
        "fk_ml_models_machine_id_machines",
        "ml_models",
        "machines",
        ["machine_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_ml_models_tag_id_industrial_tags",
        "ml_models",
        "industrial_tags",
        ["tag_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_ml_models_production_line_id_production_lines",
        "ml_models",
        "production_lines",
        ["production_line_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_ml_models_trained_by_user_id_users",
        "ml_models",
        "users",
        ["trained_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_ml_models_org_scope", "ml_models", ["organization_id", "name", "scope_type"]
    )
    op.create_index("ix_ml_models_org_machine", "ml_models", ["organization_id", "machine_id"])

    op.create_table(
        "ml_data_quality_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("tag_id", sa.String(36), nullable=True),
        sa.Column("sensor_name", sa.String(160), nullable=True),
        sa.Column("report_type", sa.String(60), nullable=False, server_default="profile"),
        sa.Column("status", sa.String(40), nullable=False, server_default="suitable"),
        sa.Column("window_start", sa.DateTime(), nullable=True),
        sa.Column("window_end", sa.DateTime(), nullable=True),
        sa.Column("observation_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("missing_percentage", sa.Float(), nullable=True),
        sa.Column("duplicate_percentage", sa.Float(), nullable=True),
        sa.Column("invalid_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("stuck", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("outlier_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("sampling_interval_seconds", sa.Float(), nullable=True),
        sa.Column("variance", sa.Float(), nullable=True),
        sa.Column("quality_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tag_id"], ["industrial_tags.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_ml_quality_org_machine",
        "ml_data_quality_reports",
        ["organization_id", "machine_id"],
    )
    op.create_index(
        "ix_ml_quality_org_tag", "ml_data_quality_reports", ["organization_id", "tag_id"]
    )
    op.create_index(
        "ix_ml_quality_org_created", "ml_data_quality_reports", ["organization_id", "created_at"]
    )
    op.create_index(
        "ix_ml_data_quality_reports_organization_id",
        "ml_data_quality_reports",
        ["organization_id"],
    )

    op.create_table(
        "ml_cleaned_readings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("tag_id", sa.String(36), nullable=True),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("source_reading_id", sa.String(36), nullable=True),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("original_value", sa.Float(), nullable=True),
        sa.Column("cleaned_value", sa.Float(), nullable=True),
        sa.Column("change_type", sa.String(40), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("cleaning_version", sa.String(40), nullable=False, server_default="1"),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tag_id"], ["industrial_tags.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_ml_cleaned_org_tag_time",
        "ml_cleaned_readings",
        ["organization_id", "tag_id", "observed_at"],
    )
    op.create_index(
        "ix_ml_cleaned_org_machine_time",
        "ml_cleaned_readings",
        ["organization_id", "machine_id", "observed_at"],
    )
    op.create_index(
        "ix_ml_cleaned_readings_organization_id", "ml_cleaned_readings", ["organization_id"]
    )

    op.create_table(
        "ml_feature_definitions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("version", sa.String(40), nullable=False, server_default="1"),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "organization_id", "name", "version", name="uq_ml_feature_org_name_version"
        ),
    )
    op.create_index(
        "ix_ml_feature_definitions_organization_id",
        "ml_feature_definitions",
        ["organization_id"],
    )

    op.create_table(
        "ml_model_evaluations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("model_id", sa.String(36), nullable=False),
        sa.Column("model_version", sa.String(40), nullable=False),
        sa.Column("evaluation_type", sa.String(60), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("baseline_metrics_json", sa.JSON(), nullable=False),
        sa.Column("dataset_start", sa.DateTime(), nullable=True),
        sa.Column("dataset_end", sa.DateTime(), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_id"], ["ml_models.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_ml_eval_org_model", "ml_model_evaluations", ["organization_id", "model_id"])
    op.create_index(
        "ix_ml_eval_org_created", "ml_model_evaluations", ["organization_id", "created_at"]
    )
    op.create_index(
        "ix_ml_model_evaluations_organization_id", "ml_model_evaluations", ["organization_id"]
    )

    op.create_table(
        "ml_model_reference_distributions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("model_id", sa.String(36), nullable=False),
        sa.Column("model_version", sa.String(40), nullable=False),
        sa.Column("feature_name", sa.String(120), nullable=False),
        sa.Column("window_start", sa.DateTime(), nullable=True),
        sa.Column("window_end", sa.DateTime(), nullable=True),
        sa.Column("sample_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("distribution_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_id"], ["ml_models.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_ml_ref_org_model_feature",
        "ml_model_reference_distributions",
        ["organization_id", "model_id", "feature_name"],
    )
    op.create_index(
        "ix_ml_model_reference_distributions_organization_id",
        "ml_model_reference_distributions",
        ["organization_id"],
    )

    op.create_table(
        "ml_inference_log",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("tag_id", sa.String(36), nullable=True),
        sa.Column("model_id", sa.String(36), nullable=True),
        sa.Column("model_version", sa.String(40), nullable=True),
        sa.Column("inference_type", sa.String(60), nullable=False),
        sa.Column("input_window_start", sa.DateTime(), nullable=True),
        sa.Column("input_window_end", sa.DateTime(), nullable=True),
        sa.Column("feature_schema_json", sa.JSON(), nullable=False),
        sa.Column("feature_hash", sa.String(64), nullable=True),
        sa.Column("output_json", sa.JSON(), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("status", sa.String(40), nullable=False, server_default="completed"),
        sa.Column("error_category", sa.String(80), nullable=True),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tag_id"], ["industrial_tags.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["model_id"], ["ml_models.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_ml_inference_org_created", "ml_inference_log", ["organization_id", "created_at"]
    )
    op.create_index(
        "ix_ml_inference_org_model", "ml_inference_log", ["organization_id", "model_id"]
    )
    op.create_index(
        "ix_ml_inference_org_machine", "ml_inference_log", ["organization_id", "machine_id"]
    )
    op.create_index("ix_ml_inference_request", "ml_inference_log", ["request_id"])
    op.create_index("ix_ml_inference_log_organization_id", "ml_inference_log", ["organization_id"])

    op.create_table(
        "ml_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("tag_id", sa.String(36), nullable=True),
        sa.Column("sensor_name", sa.String(160), nullable=True),
        sa.Column("finding_type", sa.String(60), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default="informational"),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("model_name", sa.String(160), nullable=True),
        sa.Column("model_version", sa.String(40), nullable=True),
        sa.Column("detected_at", sa.DateTime(), nullable=False),
        sa.Column("confidence_note", sa.Text(), nullable=True),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("dedupe_key", sa.String(255), nullable=False),
        sa.Column("acknowledged_by_user_id", sa.String(36), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_by_user_id", sa.String(36), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tag_id"], ["industrial_tags.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["acknowledged_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resolved_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_ml_findings_org_status", "ml_findings", ["organization_id", "status"])
    op.create_index("ix_ml_findings_org_type", "ml_findings", ["organization_id", "finding_type"])
    op.create_index(
        "ix_ml_findings_org_machine_detected",
        "ml_findings",
        ["organization_id", "machine_id", "detected_at"],
    )
    op.create_index("ix_ml_findings_org_sensor", "ml_findings", ["organization_id", "sensor_name"])
    op.create_index("ix_ml_findings_org_dedupe", "ml_findings", ["organization_id", "dedupe_key"])
    op.create_index("ix_ml_findings_organization_id", "ml_findings", ["organization_id"])

    op.create_table(
        "ml_finding_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("finding_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=True),
        sa.Column("role", sa.String(40), nullable=True),
        sa.Column("feedback", sa.String(40), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["finding_id"], ["ml_findings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_ml_feedback_org_finding", "ml_finding_feedback", ["organization_id", "finding_id"]
    )
    op.create_index(
        "ix_ml_feedback_org_created", "ml_finding_feedback", ["organization_id", "created_at"]
    )
    op.create_index(
        "ix_ml_finding_feedback_organization_id", "ml_finding_feedback", ["organization_id"]
    )

    op.create_table(
        "ml_training_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("model_name", sa.String(160), nullable=False),
        sa.Column("model_type", sa.String(80), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="queued"),
        sa.Column("requested_by_user_id", sa.String(36), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("progress", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("error_category", sa.String(80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_ml_jobs_org_status", "ml_training_jobs", ["organization_id", "status"])
    op.create_index("ix_ml_jobs_org_created", "ml_training_jobs", ["organization_id", "created_at"])
    op.create_index("ix_ml_training_jobs_organization_id", "ml_training_jobs", ["organization_id"])

    op.create_table(
        "ml_suppressed_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("tag_id", sa.String(36), nullable=True),
        sa.Column("finding_type", sa.String(60), nullable=False),
        sa.Column("dedupe_key", sa.String(255), nullable=False),
        sa.Column("reason", sa.String(80), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("suppressed_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_ml_suppressed_org_created",
        "ml_suppressed_findings",
        ["organization_id", "created_at"],
    )
    op.create_index(
        "ix_ml_suppressed_org_dedupe",
        "ml_suppressed_findings",
        ["organization_id", "dedupe_key"],
    )
    op.create_index(
        "ix_ml_suppressed_findings_organization_id",
        "ml_suppressed_findings",
        ["organization_id"],
    )

    op.create_table(
        "ml_method_recommendations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), nullable=False),
        sa.Column("machine_id", sa.String(36), nullable=True),
        sa.Column("objective", sa.String(80), nullable=False),
        sa.Column("dataset_profile_json", sa.JSON(), nullable=False),
        sa.Column("recommended_method", sa.String(80), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("minimum_data_requirement", sa.String(255), nullable=True),
        sa.Column("suitability", sa.String(40), nullable=False),
        sa.Column("expected_output", sa.Text(), nullable=True),
        sa.Column("limitations", sa.Text(), nullable=True),
        sa.Column("training_possible", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_ml_recommendations_org_machine",
        "ml_method_recommendations",
        ["organization_id", "machine_id"],
    )
    op.create_index(
        "ix_ml_recommendations_org_created",
        "ml_method_recommendations",
        ["organization_id", "created_at"],
    )
    op.create_index(
        "ix_ml_method_recommendations_organization_id",
        "ml_method_recommendations",
        ["organization_id"],
    )


def downgrade() -> None:
    op.drop_table("ml_method_recommendations")
    op.drop_table("ml_suppressed_findings")
    op.drop_table("ml_training_jobs")
    op.drop_table("ml_finding_feedback")
    op.drop_table("ml_findings")
    op.drop_table("ml_inference_log")
    op.drop_table("ml_model_reference_distributions")
    op.drop_table("ml_model_evaluations")
    op.drop_table("ml_feature_definitions")
    op.drop_table("ml_cleaned_readings")
    op.drop_table("ml_data_quality_reports")

    op.drop_index("ix_ml_models_org_machine", table_name="ml_models")
    op.drop_index("ix_ml_models_org_scope", table_name="ml_models")
    op.drop_constraint("fk_ml_models_trained_by_user_id_users", "ml_models", type_="foreignkey")
    op.drop_constraint(
        "fk_ml_models_production_line_id_production_lines", "ml_models", type_="foreignkey"
    )
    op.drop_constraint("fk_ml_models_tag_id_industrial_tags", "ml_models", type_="foreignkey")
    op.drop_constraint("fk_ml_models_machine_id_machines", "ml_models", type_="foreignkey")
    op.drop_column("ml_models", "retired_at")
    op.drop_column("ml_models", "reference_distribution_json")
    op.drop_column("ml_models", "training_job_id")
    op.drop_column("ml_models", "trained_by_user_id")
    op.drop_column("ml_models", "data_is_synthetic")
    op.drop_column("ml_models", "artifact_checksum_sha256")
    op.drop_column("ml_models", "artifact_path")
    op.drop_column("ml_models", "output_schema_json")
    op.drop_column("ml_models", "input_schema_json")
    op.drop_column("ml_models", "production_line_id")
    op.drop_column("ml_models", "tag_id")
    op.drop_column("ml_models", "machine_id")
    op.drop_column("ml_models", "scope_type")
    op.drop_column("ml_models", "description")
