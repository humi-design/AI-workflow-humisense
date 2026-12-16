"""AI Companion conversations, grounded answers and action handoff."""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.companion.context import CompanionContextAssembler
from app.companion.contracts import ContextReference, json_safe
from app.copilot.investigation import CopilotInvestigationService
from app.core.config import Settings
from app.core.errors import (
    AppError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.llm.base import ChatMessage, ChatRole, LLMRequest
from app.models.collaboration import Conversation, Message
from app.models.enums import (
    ConversationChannel,
    ConversationStatus,
    MessageRole,
    WorkItemPriority,
)
from app.repositories.base import utcnow
from app.repositories.collaboration import ConversationRepository, MessageRepository
from app.schemas.collaboration import ConversationCreate, MessageCreate
from app.schemas.companion import (
    CompanionCitationRead,
    CompanionContextRef,
    CompanionContextSectionRead,
    CompanionConversationCreate,
    CompanionConversationDetail,
    CompanionConversationRead,
    CompanionConversationUpdate,
    CompanionHandoffRead,
    CompanionHandoffRequest,
    CompanionMessageCreate,
    CompanionMessageRead,
)
from app.schemas.work import ApprovalCreate, TaskCreate
from app.schemas.workforce import WorkforceRunStart
from app.services.collaboration import ConversationService
from app.services.llm_gateway import LLMGateway
from app.services.operations import AuditService
from app.services.permissions import AI_READ, COPILOT_USE, WORK_WRITE
from app.services.work import ApprovalService, TaskService
from app.services.workforce import WorkforceService

logger = logging.getLogger(__name__)

_SURFACE = "companion"
_DEFAULT_TITLE = "New companion conversation"
_CITATION_RE = re.compile(r"\[C(\d+)\]")


def _value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


class CompanionService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repo = ConversationRepository(session)
        self.messages = MessageRepository(session)
        self.conversations = ConversationService(session)
        self.assembler = CompanionContextAssembler(session, settings)
        self.tasks = TaskService(session)
        self.approvals = ApprovalService(session)
        self.audit = AuditService(session)

    async def create(
        self,
        *,
        organization_id: str,
        user_id: str,
        payload: CompanionConversationCreate,
    ) -> Conversation:
        refs = [ContextReference(**item.model_dump()) for item in payload.context_refs]
        title = (payload.title or "").strip() or _DEFAULT_TITLE
        title = title[:255]
        conversation = await self.conversations.create(
            organization_id=organization_id,
            created_by_user_id=user_id,
            allow_companion=True,
            payload=ConversationCreate(
                title=title,
                channel=ConversationChannel.INTERNAL,
                metadata_json={
                    "surface": _SURFACE,
                    "context_refs": [ref.as_dict() for ref in refs],
                    "retention_days": self.settings.companion_retention_days,
                },
            ),
        )
        await self.audit.record(
            organization_id=organization_id,
            action="companion.conversation.created",
            entity_type="conversation",
            entity_id=conversation.id,
            actor_user_id=user_id,
            after={"title": conversation.title, "context_refs": [ref.as_dict() for ref in refs]},
        )
        return conversation

    async def list(
        self,
        *,
        organization_id: str,
        user_id: str,
        query: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        cutoff = utcnow() - timedelta(days=self.settings.companion_retention_days)
        return await self.repo.list_surface_for_user(
            organization_id=organization_id,
            user_id=user_id,
            surface=_SURFACE,
            query=query,
            updated_after=cutoff,
            limit=limit,
            offset=offset,
        )

    async def get(
        self, *, organization_id: str, conversation_id: str, user_id: str
    ) -> Conversation:
        conversation = await self.repo.get(
            organization_id=organization_id, entity_id=conversation_id
        )
        if conversation is None or conversation.created_by_user_id != user_id:
            raise NotFoundError("The companion conversation was not found.")
        if (conversation.metadata_json or {}).get("surface") != _SURFACE:
            raise NotFoundError("The companion conversation was not found.")
        cutoff = utcnow() - timedelta(days=self.settings.companion_retention_days)
        if conversation.updated_at < cutoff:
            raise NotFoundError("The companion conversation has expired.")
        return conversation

    async def update(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        payload: CompanionConversationUpdate,
    ) -> Conversation:
        conversation = await self.get(
            organization_id=organization_id, conversation_id=conversation_id, user_id=user_id
        )
        title = payload.title.strip()
        if not title:
            raise BadRequestError("A conversation title is required.")
        conversation.title = title[:255]
        metadata = dict(conversation.metadata_json or {})
        if payload.context_refs is not None:
            metadata["context_refs"] = [
                ContextReference(**item.model_dump()).as_dict() for item in payload.context_refs
            ]
        conversation.metadata_json = metadata
        await self.session.flush()
        await self.session.refresh(conversation)
        await self.audit.record(
            organization_id=organization_id,
            action="companion.conversation.updated",
            entity_type="conversation",
            entity_id=conversation.id,
            actor_user_id=user_id,
            after={
                "title": conversation.title,
                "context_refs": metadata.get("context_refs", []),
            },
        )
        return conversation

    async def delete(self, *, organization_id: str, conversation_id: str, user_id: str) -> None:
        conversation = await self.get(
            organization_id=organization_id, conversation_id=conversation_id, user_id=user_id
        )
        await self.repo.soft_delete(conversation)
        await self.audit.record(
            organization_id=organization_id,
            action="companion.conversation.deleted",
            entity_type="conversation",
            entity_id=conversation.id,
            actor_user_id=user_id,
            after={
                "title": conversation.title,
                "retention_days": self.settings.companion_retention_days,
            },
        )

    async def detail(
        self, *, organization_id: str, conversation_id: str, user_id: str
    ) -> CompanionConversationDetail:
        conversation = await self.get(
            organization_id=organization_id, conversation_id=conversation_id, user_id=user_id
        )
        messages = await self.messages.list_for_conversation(
            organization_id=organization_id, conversation_id=conversation.id
        )
        latest = next(
            (message for message in reversed(messages) if message.role == MessageRole.ASSISTANT),
            None,
        )
        metadata = (latest.metadata_json or {}) if latest else {}
        return CompanionConversationDetail(
            conversation=self._conversation_read(conversation, message_count=len(messages)),
            messages=[self._message_read(message) for message in messages],
            citations=[CompanionCitationRead(**item) for item in metadata.get("citations", [])],
            context_sections=[
                CompanionContextSectionRead(**item) for item in metadata.get("context_sections", [])
            ],
            warnings=list(metadata.get("warnings", [])),
        )

    async def send_message(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        permissions: tuple[str, ...] | set[str] | frozenset[str],
        payload: CompanionMessageCreate,
        request_id: str | None = None,
    ) -> CompanionConversationDetail:
        if not self.settings.companion_enabled:
            raise ServiceUnavailableError("The AI Companion is disabled.")
        conversation = await self.get(
            organization_id=organization_id, conversation_id=conversation_id, user_id=user_id
        )
        if conversation.status in {ConversationStatus.CLOSED, ConversationStatus.ARCHIVED}:
            raise ConflictError("This companion conversation is closed.")
        refs = [ContextReference(**item.model_dump()) for item in payload.context_refs] or [
            ContextReference(**item)
            for item in (conversation.metadata_json or {}).get("context_refs", [])
        ]
        assembly = await self.assembler.assemble(
            organization_id=organization_id,
            user_id=user_id,
            question=payload.content,
            permissions=permissions,
            context_refs=refs,
            exclude_conversation_id=conversation.id,
        )
        user_message = await self.conversations.add_message(
            organization_id=organization_id,
            conversation_id=conversation.id,
            sender_user_id=user_id,
            allow_companion=True,
            payload=MessageCreate(
                role=MessageRole.USER,
                content=payload.content,
                metadata_json={
                    "surface": _SURFACE,
                    "context_refs": [ref.as_dict() for ref in refs],
                },
            ),
        )
        messages = await self.messages.list_for_conversation(
            organization_id=organization_id, conversation_id=conversation.id
        )
        history = messages[:-1][-self.settings.companion_max_history_messages :]
        content, provider, model, used_llm, tokens = await self._generate(
            organization_id=organization_id,
            user_id=user_id,
            question=payload.content,
            assembly=assembly,
            history=history,
        )
        content = self._sanitize_citations(content, assembly)
        assistant_message = await self.conversations.add_message(
            organization_id=organization_id,
            conversation_id=conversation.id,
            sender_user_id=None,
            allow_companion=True,
            payload=MessageCreate(
                role=MessageRole.ASSISTANT,
                content=content,
                token_count=tokens,
                metadata_json={
                    "surface": _SURFACE,
                    "provider": provider,
                    "model": model,
                    "used_llm": used_llm,
                    "citations": assembly.citations,
                    "context_sections": [section.as_dict() for section in assembly.sections],
                    "warnings": assembly.warnings,
                    "context_refs": [ref.as_dict() for ref in refs],
                    "context_chars": assembly.total_chars,
                },
            ),
        )
        metadata = dict(conversation.metadata_json or {})
        metadata["context_refs"] = [ref.as_dict() for ref in refs]
        metadata["last_context_sections"] = [section.as_dict() for section in assembly.sections]
        metadata["retention_days"] = self.settings.companion_retention_days
        conversation.metadata_json = metadata
        if conversation.title == _DEFAULT_TITLE:
            conversation.title = self._title_from_question(payload.content)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="companion.message.sent",
            entity_type="conversation",
            entity_id=conversation.id,
            actor_user_id=user_id,
            after={
                "user_message_id": user_message.id,
                "assistant_message_id": assistant_message.id,
                "provider": provider,
                "used_llm": used_llm,
                "citation_count": len(assembly.citations),
                "context_chars": assembly.total_chars,
                "request_id": request_id,
            },
        )
        await self.session.refresh(conversation)
        return await self.detail(
            organization_id=organization_id,
            conversation_id=conversation.id,
            user_id=user_id,
        )

    async def handoff(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        user_id: str,
        permissions: tuple[str, ...] | set[str] | frozenset[str],
        payload: CompanionHandoffRequest,
        request_id: str | None = None,
    ) -> CompanionHandoffRead:
        conversation = await self.get(
            organization_id=organization_id, conversation_id=conversation_id, user_id=user_id
        )
        permission_set = set(permissions)
        summary = await self._conversation_summary(
            organization_id=organization_id, conversation_id=conversation.id
        )
        title = (payload.title or "").strip() or conversation.title or "Companion handoff"
        title = title[:255]
        instructions = (payload.instructions or "").strip()
        description = "\n\n".join(
            part for part in [instructions, "Conversation summary:", summary] if part
        )[:10000]
        priority = WorkItemPriority(payload.priority)
        if payload.type == "task":
            self._require(permission_set, WORK_WRITE, "You cannot create tasks.")
            task = await self.tasks.create(
                organization_id=organization_id,
                payload=TaskCreate(
                    title=title,
                    description=description,
                    priority=priority,
                    category="companion_task",
                    assigned_employee_id=payload.assigned_employee_id,
                    metadata_json={
                        "companion_conversation_id": conversation.id,
                        "handoff_type": "task",
                    },
                ),
                created_by_user_id=user_id,
            )
            result = CompanionHandoffRead(
                type="task",
                status=_value(task.status),
                conversation_id=conversation.id,
                task_id=task.id,
                message=f"Created task {task.title}.",
            )
        elif payload.type == "report":
            self._require(permission_set, WORK_WRITE, "You cannot create report requests.")
            task = await self.tasks.create(
                organization_id=organization_id,
                payload=TaskCreate(
                    title=f"Report: {title}"[:255],
                    description=description,
                    priority=priority,
                    category="report_request",
                    assigned_employee_id=payload.assigned_employee_id,
                    ai_required=True,
                    metadata_json={
                        "companion_conversation_id": conversation.id,
                        "handoff_type": "report",
                        "deliverable": "report",
                    },
                ),
                created_by_user_id=user_id,
            )
            result = CompanionHandoffRead(
                type="report",
                status=_value(task.status),
                conversation_id=conversation.id,
                task_id=task.id,
                message=f"Created report request {task.title}.",
            )
        elif payload.type == "workforce":
            self._require(permission_set, WORK_WRITE, "You cannot create workforce assignments.")
            self._require(permission_set, AI_READ, "You cannot assign AI workforce agents.")
            workforce = WorkforceService(self.session, settings=self.settings)
            agent_key = payload.agent_key or "general-work-assistant"
            agent = await workforce.agents.get_by_key(
                organization_id=organization_id, key=agent_key
            )
            if agent is None:
                await workforce.ensure_default_agents(
                    organization_id=organization_id, actor_user_id=user_id
                )
                agent = await workforce.agents.get_by_key(
                    organization_id=organization_id, key=agent_key
                )
            if agent is None:
                raise BadRequestError("The requested workforce agent is not installed.")
            run = await workforce.start_run(
                organization_id=organization_id,
                payload=WorkforceRunStart(
                    agent_id=agent.id,
                    input_text=(instructions or summary or title)[:20000],
                    context={
                        "companion_conversation_id": conversation.id,
                        "companion_summary": summary,
                        "context_refs": (conversation.metadata_json or {}).get("context_refs", []),
                    },
                ),
                actor_user_id=user_id,
                permissions=permission_set,
            )
            result = CompanionHandoffRead(
                type="workforce",
                status=run.status,
                conversation_id=conversation.id,
                task_id=(run.metadata_json or {}).get("task_id"),
                run_id=run.id,
                message=f"Assigned {agent.name} to this conversation.",
            )
        elif payload.type == "investigation":
            self._require(permission_set, COPILOT_USE, "You cannot run investigations.")
            refs = (conversation.metadata_json or {}).get("context_refs", [])
            asset_id = next((ref.get("id") for ref in refs if ref.get("type") == "machine"), None)
            production_line_id = next(
                (ref.get("id") for ref in refs if ref.get("type") == "production_line"),
                None,
            )
            investigation = await CopilotInvestigationService(
                self.session, self.settings
            ).investigate(
                organization_id=organization_id,
                user_id=user_id,
                question=(instructions or summary or title)[:20000],
                permissions=tuple(permission_set),
                asset_id=asset_id,
                production_line_id=production_line_id,
                request_id=request_id,
            )
            result = CompanionHandoffRead(
                type="investigation",
                status=investigation.status,
                conversation_id=conversation.id,
                investigation_id=investigation.investigation_id,
                message="Started an Industrial Copilot investigation from this conversation.",
            )
        else:
            self._require(permission_set, WORK_WRITE, "You cannot request approvals.")
            task = await self.tasks.create(
                organization_id=organization_id,
                payload=TaskCreate(
                    title=title,
                    description=description,
                    priority=priority,
                    category="companion_approval",
                    assigned_employee_id=payload.assigned_employee_id,
                    requires_approval=True,
                    metadata_json={
                        "companion_conversation_id": conversation.id,
                        "handoff_type": "approval",
                    },
                ),
                created_by_user_id=user_id,
            )
            approval = await self.approvals.create(
                organization_id=organization_id,
                task_id=task.id,
                requested_by_user_id=user_id,
                payload=ApprovalCreate(
                    proposed_action="companion.requested_action",
                    target_type="companion_conversation",
                    target_id=conversation.id,
                    change_summary=title,
                    payload={
                        "handoff_type": "approval",
                        "conversation_id": conversation.id,
                        "instructions": instructions,
                        "summary": summary,
                        "context_refs": (conversation.metadata_json or {}).get("context_refs", []),
                    },
                    expires_at=utcnow()
                    + timedelta(hours=self.settings.companion_action_expiry_hours),
                ),
            )
            result = CompanionHandoffRead(
                type="approval",
                status=_value(approval.status),
                conversation_id=conversation.id,
                task_id=task.id,
                approval_id=approval.id,
                requires_approval=True,
                message="Created an approval request. A different employee must decide it.",
            )
        await self.conversations.add_message(
            organization_id=organization_id,
            conversation_id=conversation.id,
            sender_user_id=None,
            allow_companion=True,
            payload=MessageCreate(
                role=MessageRole.ASSISTANT,
                content=result.message,
                metadata_json={"surface": _SURFACE, "handoff": result.model_dump(mode="json")},
            ),
        )
        await self.audit.record(
            organization_id=organization_id,
            action="companion.handoff.created",
            entity_type="conversation",
            entity_id=conversation.id,
            actor_user_id=user_id,
            after=result.model_dump(mode="json"),
            request_id=request_id,
        )
        return result

    async def _generate(
        self,
        *,
        organization_id: str,
        user_id: str,
        question: str,
        assembly: Any,
        history: list[Message],
    ) -> tuple[str, str | None, str | None, bool, int]:
        messages: list[ChatMessage] = [
            ChatMessage(role=ChatRole.SYSTEM, content=assembly.prompt_text),
        ]
        for message in history:
            if message.role == MessageRole.USER:
                messages.append(ChatMessage(role=ChatRole.USER, content=message.content))
            elif message.role == MessageRole.ASSISTANT:
                messages.append(ChatMessage(role=ChatRole.ASSISTANT, content=message.content))
        messages.append(ChatMessage(role=ChatRole.USER, content=question))
        try:
            response = await LLMGateway(self.session, settings=self.settings).complete(
                organization_id=organization_id,
                request=LLMRequest(
                    messages=messages,
                    temperature=self.settings.companion_llm_temperature,
                    max_tokens=self.settings.companion_llm_max_tokens,
                ),
                operation="companion_message",
                user_id=user_id,
            )
            return (
                response.content.strip(),
                response.provider,
                response.model,
                True,
                response.usage.total_tokens,
            )
        except AppError as exc:
            logger.info(
                "companion_llm_fallback",
                extra={"event": "companion_llm_fallback", "reason": exc.code},
            )
        except Exception as exc:  # noqa: BLE001 - provider failure must not break the thread
            logger.warning(
                "companion_llm_failed",
                extra={"event": "companion_llm_failed", "reason": type(exc).__name__},
            )
        return self._fallback_answer(question, assembly), None, None, False, 0

    def _fallback_answer(self, question: str, assembly: Any) -> str:
        lines = [f"Your question: {question}"]
        if assembly.items:
            lines.append("I found the following authorized workspace context:")
            for item in assembly.items[:6]:
                lines.append(
                    f"[{item.citation_id}] {item.source_type} · {item.title}: {item.excerpt[:420]}"
                )
            lines.append(
                "I can prepare a task, report, investigation, workforce assignment or approval "
                "request from this thread. I cannot execute consequential actions without approval."
            )
        else:
            lines.append(
                "No matching authorized workspace context was found. I can still help structure "
                "the question, draft a deliverable or create a task for a human to review."
            )
        if assembly.warnings:
            lines.append("Limitations: " + " ".join(assembly.warnings[:3]))
        return "\n\n".join(lines)

    def _sanitize_citations(self, content: str, assembly: Any) -> str:
        valid = {item.citation_id for item in assembly.items}
        content = _CITATION_RE.sub(
            lambda match: (
                match.group(0) if f"C{match.group(1)}" in valid else "[unverified source]"
            ),
            content,
        )
        if valid and not _CITATION_RE.search(content):
            content += "\n\nSources: " + ", ".join(
                f"[{item.citation_id}] {item.title}" for item in assembly.items[:6]
            )
        return content

    async def _conversation_summary(self, *, organization_id: str, conversation_id: str) -> str:
        messages = await self.messages.list_for_conversation(
            organization_id=organization_id, conversation_id=conversation_id
        )
        lines = [
            f"{_value(message.role)}: {message.content[:900]}"
            for message in messages[-10:]
            if message.role in {MessageRole.USER, MessageRole.ASSISTANT}
        ]
        return "\n".join(lines)[:6000]

    def read_conversation(
        self, conversation: Conversation, *, message_count: int = 0
    ) -> CompanionConversationRead:
        return self._conversation_read(conversation, message_count=message_count)

    def _conversation_read(
        self, conversation: Conversation, *, message_count: int = 0
    ) -> CompanionConversationRead:
        metadata = conversation.metadata_json or {}
        return CompanionConversationRead(
            id=conversation.id,
            organization_id=conversation.organization_id,
            created_by_user_id=conversation.created_by_user_id,
            title=conversation.title,
            status=_value(conversation.status),
            context_refs=[CompanionContextRef(**item) for item in metadata.get("context_refs", [])],
            retention_days=int(
                metadata.get("retention_days", self.settings.companion_retention_days)
            ),
            message_count=message_count,
            last_message_at=conversation.last_message_at,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )

    def _message_read(self, message: Message) -> CompanionMessageRead:
        metadata = message.metadata_json or {}
        return CompanionMessageRead(
            id=message.id,
            organization_id=message.organization_id,
            conversation_id=message.conversation_id,
            sender_user_id=message.sender_user_id,
            sequence=message.sequence,
            role=message.role,
            content=message.content,
            token_count=message.token_count,
            metadata_json=json_safe(metadata),
            citations=[CompanionCitationRead(**item) for item in metadata.get("citations", [])],
            context_refs=[CompanionContextRef(**item) for item in metadata.get("context_refs", [])],
            provider=metadata.get("provider"),
            model=metadata.get("model"),
            used_llm=bool(metadata.get("used_llm", False)),
            created_at=message.created_at,
        )

    def _title_from_question(self, question: str) -> str:
        cleaned = " ".join(question.strip().split())
        return (cleaned[:80] or _DEFAULT_TITLE)[:255]

    def _require(self, permissions: set[str], permission: str, message: str) -> None:
        if permission not in permissions:
            raise ForbiddenError(message)
