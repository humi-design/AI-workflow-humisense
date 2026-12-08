"""Seed a clearly labelled synthetic industrial dataset.

Usage:
    python -m app.cli.ml_synthetic --organization-slug demo --scenario mixed
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import Database
from app.ml.synthetic import seed_organization
from app.repositories.organization import OrganizationRepository


async def seed(slug: str, scenario: str, seed_value: int, machines: int) -> dict[str, object]:
    settings = get_settings()
    configure_logging(settings)
    database = Database(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle_seconds=settings.db_pool_recycle_seconds,
        connect_timeout_seconds=settings.db_connect_timeout_seconds,
    )
    try:
        async with database.session_factory()() as session:
            organization = await OrganizationRepository(session).get_by_slug(slug)
            if organization is None:
                raise SystemExit(f"Organization {slug!r} was not found.")
            result = await seed_organization(
                session,
                organization_id=organization.id,
                scenario=scenario,
                seed=seed_value,
                machines=machines,
            )
            await session.commit()
            return result
    finally:
        await database.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed SYNTHETIC Layer 06 industrial data.")
    parser.add_argument("--organization-slug", required=True)
    parser.add_argument("--scenario", default="mixed")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--machines", type=int, default=2)
    args = parser.parse_args()
    result = asyncio.run(seed(args.organization_slug, args.scenario, args.seed, args.machines))
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
