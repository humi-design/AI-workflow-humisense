"""Copilot conversation orchestration on top of the collaboration tables."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.investigation import CopilotInvestigationService
from app.core.config import Settings
from app.core.errors import ForbiddenError, NotFoundError
from app.models.collaboration import Conversation
from app.models.enums import ConversationChannel, ConversationStatus, MessageRole
from app.models.industrial import Machine, ProductionLine
from app.repositories.copilot import CopilotInvestigationRepository
from app.schemas.collaboration import ConversationCreate, MessageCreate
from app.schemas.copilot import (
    CopilotConversationCreate,
    CopilotConversationUpdate,
    CopilotInvestigationRead,
    CopilotMessageCreate,
)
from app.services.collaboration import ConversationService
from app.services.permissions import COPILOT_MANAGE

_COPILOT_SURFACE = "copilot"


class CopilotConversationService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.conversations = ConversationService(session)
        self.investigations = CopilotInvestigationRepository(session)
        self.investigation_service = CopilotInvestigationService(session, settings)

    async def create(
        self,
        *,
        organization_id: str,
        user_id: str,
        payload: CopilotConversationCreate,
    ) -> Conversation:
        await self._validate_scope(
            organization_id=organization_id,
            asset_id=payload.asset_id,
            production_line_id=payload.production_line_id,
        )
        title = payload.title or "Copilot investigation"
        return await self.conversations.create(
            organization_id=organization_id,
            created_by_user_id=user_id,
            payload=ConversationCreate(
                title=title[:255],
                channel=ConversationChannel.API,
                metadata_json={
                    "surface": _COPILOT_SURFACE,
                    "asset_id": payload.asset_id,
                    "production_line_id": payload.production_line_id,
                },
            ),
        )

    async def list(
        self,
        *,
        organization_id: str,
        user_id: str,
        include_organization: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        stmt = (
            select(Conversation)
            .where(
                Conversation.organization_id == organization_id,
                Conversation.deleted_at.is_(None),
                Conversation.metadata_json["surface"].as_string() == _COPILOT_SURFACE,
            )
            .order_by(Conversation.updated_at.desc())
            .limit(min(max(limit, 1), 200))
            .offset(max(offset, 0))
        )
        if not include_organization:
            stmt = stmt.where(Conversation.created_by_user_id == user_id)
        return list((await self.session.execute(stmt)).scalars().all())

    async def get(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        permissions: tuple[str, ...],
    ) -> Conversation:
        conversation = await self.conversations.get_or_404(
            organization_id=organization_id, conversation_id=conversation_id
        )
        metadata = conversation.metadata_json or {}
        if metadata.get("surface") != _COPILOT_SURFACE:
            raise NotFoundError("The Copilot conversation was not found.")
        if conversation.created_by_user_id != user_id and COPILOT_MANAGE not in permissions:
            raise NotFoundError("The Copilot conversation was not found.")
        return conversation

    async def update(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        permissions: tuple[str, ...],
        payload: CopilotConversationUpdate,
    ) -> Conversation:
        conversation = await self.get(
            organization_id=organization_id,
            conversation_id=conversation_id,
            user_id=user_id,
            permissions=permissions,
        )
        values = payload.model_dump(exclude_unset=True)
        for key, value in values.items():
            setattr(conversation, key, value)
        await self.session.flush()
        await self.session.refresh(conversation)
        return conversation

    async def detail(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        permissions: tuple[str, ...],
    ) -> dict[str, Any]:
        conversation = await self.get(
            organization_id=organization_id,
            conversation_id=conversation_id,
            user_id=user_id,
            permissions=permissions,
        )
        messages = await self.conversations.list_messages(
            organization_id=organization_id, conversation_id=conversation.id
        )
        records = await self.investigations.list_for_conversation(
            organization_id=organization_id, conversation_id=conversation.id
        )
        investigations = []
        for record in records:
            result = await self.investigation_service.result_for(
                organization_id=organization_id,
                investigation_id=record.id,
                permissions=permissions,
            )
            investigations.append(CopilotInvestigationRead.model_validate(result.as_dict()))
        return {
            "conversation": conversation,
            "messages": messages,
            "investigations": investigations,
        }

    async def send_message(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        permissions: tuple[str, ...],
        payload: CopilotMessageCreate,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        conversation = await self.get(
            organization_id=organization_id,
            conversation_id=conversation_id,
            user_id=user_id,
            permissions=permissions,
        )
        if conversation.status == ConversationStatus.CLOSED:
            raise ForbiddenError("This Copilot conversation is closed.")
        user_message = await self.conversations.add_message(
            organization_id=organization_id,
            conversation_id=conversation.id,
            sender_user_id=user_id,
            payload=MessageCreate(
                role=MessageRole.USER,
                content=payload.content,
                metadata_json={"surface": _COPILOT_SURFACE},
            ),
        )
        result = await self.investigation_service.investigate(
            organization_id=organization_id,
            user_id=user_id,
            question=payload.content,
            permissions=permissions,
            conversation=conversation,
            asset_id=payload.asset_id,
            production_line_id=payload.production_line_id,
            start=payload.time_start,
            end=payload.time_end,
            message_id=user_message.id,
            request_id=request_id,
        )
        assistant_message = await self.conversations.add_message(
            organization_id=organization_id,
            conversation_id=conversation.id,
            sender_user_id=None,
            payload=MessageCreate(
                role=MessageRole.ASSISTANT,
                content=result.summary,
                metadata_json={
                    "surface": _COPILOT_SURFACE,
                    "investigation_id": result.investigation_id,
                    "intent": result.intent.intent,
                    "confidence": result.confidence,
                    "synthetic": result.synthetic,
                    "source_count": len(result.sources),
                },
            ),
        )
        await self.session.refresh(conversation)
        return {
            "conversation": conversation,
            "user_message": user_message,
            "assistant_message": assistant_message,
            "investigation": CopilotInvestigationRead.model_validate(result.as_dict()),
        }

    async def _validate_scope(
        self,
        *,
        organization_id: str,
        asset_id: str | None,
        production_line_id: str | None,
    ) -> None:
        if asset_id:
            machine = (
                await self.session.execute(
                    select(Machine).where(
                        Machine.id == asset_id,
                        Machine.organization_id == organization_id,
                        Machine.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if machine is None:
                raise NotFoundError("The requested machine was not found.")
        if production_line_id:
            line = (
                await self.session.execute(
                    select(ProductionLine).where(
                        ProductionLine.id == production_line_id,
                        ProductionLine.organization_id == organization_id,
                        ProductionLine.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if line is None:
                raise NotFoundError("The requested production line was not found.")
