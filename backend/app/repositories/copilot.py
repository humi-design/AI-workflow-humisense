"""Organization-scoped repositories for Layer 07 records."""

from __future__ import annotations

from sqlalchemy import or_, select

from app.models.copilot import (
    CopilotAction,
    CopilotEvidence,
    CopilotInvestigation,
    CopilotKnowledgeLink,
    CopilotRecommendation,
)
from app.repositories.base import BaseRepository


class CopilotInvestigationRepository(BaseRepository[CopilotInvestigation]):
    model = CopilotInvestigation

    async def list_for_user(
        self,
        *,
        organization_id: str,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotInvestigation]:
        stmt = (
            select(CopilotInvestigation)
            .where(
                *self._scoped_where(organization_id),
                CopilotInvestigation.user_id == user_id,
            )
            .order_by(CopilotInvestigation.created_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_organization(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[CopilotInvestigation]:
        stmt = (
            select(CopilotInvestigation)
            .where(*self._scoped_where(organization_id))
            .order_by(CopilotInvestigation.created_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_conversation(
        self, *, organization_id: str, conversation_id: str, limit: int = 20
    ) -> list[CopilotInvestigation]:
        stmt = (
            select(CopilotInvestigation)
            .where(
                *self._scoped_where(organization_id),
                CopilotInvestigation.conversation_id == conversation_id,
            )
            .order_by(CopilotInvestigation.created_at.desc())
            .limit(min(max(limit, 1), 100))
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CopilotEvidenceRepository(BaseRepository[CopilotEvidence]):
    model = CopilotEvidence

    async def list_for_investigation(
        self, *, organization_id: str, investigation_id: str
    ) -> list[CopilotEvidence]:
        stmt = (
            select(CopilotEvidence)
            .where(
                *self._scoped_where(organization_id),
                CopilotEvidence.investigation_id == investigation_id,
            )
            .order_by(CopilotEvidence.created_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CopilotRecommendationRepository(BaseRepository[CopilotRecommendation]):
    model = CopilotRecommendation

    async def list_for_user(
        self,
        *,
        organization_id: str,
        user_id: str,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotRecommendation]:
        stmt = (
            select(CopilotRecommendation)
            .join(
                CopilotInvestigation,
                CopilotInvestigation.id == CopilotRecommendation.investigation_id,
            )
            .where(
                *self._scoped_where(organization_id),
                CopilotInvestigation.user_id == user_id,
            )
        )
        if status:
            stmt = stmt.where(CopilotRecommendation.status == status)
        stmt = (
            stmt.order_by(CopilotRecommendation.created_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_organization(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[CopilotRecommendation]:
        stmt = (
            select(CopilotRecommendation)
            .where(*self._scoped_where(organization_id))
            .order_by(CopilotRecommendation.created_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_investigation(
        self, *, organization_id: str, investigation_id: str
    ) -> list[CopilotRecommendation]:
        stmt = (
            select(CopilotRecommendation)
            .where(
                *self._scoped_where(organization_id),
                CopilotRecommendation.investigation_id == investigation_id,
            )
            .order_by(CopilotRecommendation.created_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CopilotActionRepository(BaseRepository[CopilotAction]):
    model = CopilotAction

    async def list_filtered(
        self,
        *,
        organization_id: str,
        user_id: str | None = None,
        status: str | None = None,
        include_pending_approvals: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotAction]:
        conditions = list(self._scoped_where(organization_id))
        if user_id:
            if include_pending_approvals:
                conditions.append(
                    or_(
                        CopilotAction.created_by_user_id == user_id,
                        CopilotAction.status == "pending_approval",
                    )
                )
            else:
                conditions.append(CopilotAction.created_by_user_id == user_id)
        if status:
            conditions.append(CopilotAction.status == status)
        stmt = (
            select(CopilotAction)
            .where(*conditions)
            .order_by(CopilotAction.created_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        return list((await self._session.execute(stmt)).scalars().all())


class CopilotKnowledgeLinkRepository(BaseRepository[CopilotKnowledgeLink]):
    model = CopilotKnowledgeLink

    async def list_for_document(
        self, *, organization_id: str, document_id: str
    ) -> list[CopilotKnowledgeLink]:
        stmt = select(CopilotKnowledgeLink).where(
            *self._scoped_where(organization_id),
            CopilotKnowledgeLink.document_id == document_id,
        )
        return list((await self._session.execute(stmt)).scalars().all())
