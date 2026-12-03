"""Data access layer. Repositories always require an organization scope."""

from app.repositories.base import BaseRepository
from app.repositories.organization import OrganizationRepository
from app.repositories.user import UserRepository

__all__ = ["BaseRepository", "OrganizationRepository", "UserRepository"]
