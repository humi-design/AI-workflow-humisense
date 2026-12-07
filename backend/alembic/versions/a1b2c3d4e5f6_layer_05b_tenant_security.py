"""layer 05b tenant email, branding and passkeys

Revision ID: a1b2c3d4e5f6
Revises: 2645bbcf9557
Create Date: 2026-12-05 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "2645bbcf9557"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("brand_name", sa.String(length=160), nullable=True))
    op.add_column(
        "organizations", sa.Column("brand_primary_color", sa.String(length=7), nullable=True)
    )
    op.add_column(
        "organizations", sa.Column("brand_logo_url", sa.String(length=500), nullable=True)
    )
    op.add_column(
        "organizations",
        sa.Column("smtp_enabled", sa.Boolean(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("organizations", sa.Column("smtp_host", sa.String(length=255), nullable=True))
    op.add_column(
        "organizations",
        sa.Column("smtp_port", sa.Integer(), server_default=sa.text("587"), nullable=False),
    )
    op.add_column("organizations", sa.Column("smtp_username", sa.String(length=255), nullable=True))
    op.add_column("organizations", sa.Column("smtp_password_encrypted", sa.Text(), nullable=True))
    op.add_column(
        "organizations",
        sa.Column("smtp_use_tls", sa.Boolean(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "organizations",
        sa.Column("smtp_use_ssl", sa.Boolean(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "organizations", sa.Column("email_from_address", sa.String(length=255), nullable=True)
    )
    op.add_column(
        "organizations", sa.Column("email_from_name", sa.String(length=160), nullable=True)
    )

    op.create_table(
        "webauthn_credentials",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("credential_id", sa.String(length=255), nullable=False),
        sa.Column("public_key", sa.LargeBinary(length=2048), nullable=False),
        sa.Column("sign_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("transports", sa.JSON(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("aaguid", sa.String(length=36), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_webauthn_credentials_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webauthn_credentials")),
        sa.UniqueConstraint("credential_id", name="uq_webauthn_credentials_credential_id"),
    )
    op.create_index(
        op.f("ix_webauthn_credentials_user_id"), "webauthn_credentials", ["user_id"], unique=False
    )
    op.create_index(
        "ix_webauthn_credentials_user_created",
        "webauthn_credentials",
        ["user_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "webauthn_challenges",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=True),
        sa.Column("challenge", sa.String(length=128), nullable=False),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_webauthn_challenges_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_webauthn_challenges_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webauthn_challenges")),
        sa.UniqueConstraint("challenge"),
    )
    op.create_index(
        op.f("ix_webauthn_challenges_user_id"), "webauthn_challenges", ["user_id"], unique=False
    )
    op.create_index(
        "ix_webauthn_challenges_user_expires",
        "webauthn_challenges",
        ["user_id", "expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_webauthn_challenges_consumed", "webauthn_challenges", ["consumed_at"], unique=False
    )


def downgrade() -> None:
    # Dropping the tables also drops their indexes and foreign keys.
    op.drop_table("webauthn_challenges")
    op.drop_table("webauthn_credentials")
    for column in [
        "email_from_name",
        "email_from_address",
        "smtp_use_ssl",
        "smtp_use_tls",
        "smtp_password_encrypted",
        "smtp_username",
        "smtp_port",
        "smtp_host",
        "smtp_enabled",
        "brand_logo_url",
        "brand_primary_color",
        "brand_name",
    ]:
        op.drop_column("organizations", column)
