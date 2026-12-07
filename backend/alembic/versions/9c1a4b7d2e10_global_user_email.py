"""global user email identity

Revision ID: 9c1a4b7d2e10
Revises: fe0bb3de552f
Create Date: 2026-12-05 10:40:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "9c1a4b7d2e10"
down_revision: str | None = "fe0bb3de552f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_users_organization_email", "users", type_="unique")
    op.create_unique_constraint("uq_users_email", "users", ["email"])


def downgrade() -> None:
    op.drop_constraint("uq_users_email", "users", type_="unique")
    op.create_unique_constraint(
        "uq_users_organization_email", "users", ["organization_id", "email"]
    )
