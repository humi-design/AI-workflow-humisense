"""Layer 12 organizational memory ingestion, retrieval and feedback."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError, ForbiddenError, NotFoundError
from app.memory.contracts import (
    ACCESS_SCOPES,
    FEEDBACK_TYPES,
    LEARNING_EVENT_TYPES,
    MEMORY_TYPES,
    SEARCH_MODES,
    VERIFICATION_STATUSES,
    MemoryAccessScope,
    MemoryFeedbackType,
    MemoryLearningEventType,
    MemorySearchMode,
    MemorySourceType,
    MemoryType,
    MemoryVerificationStatus,
)
from app.memory.embeddings import EmbeddingService, cosine, embedding_payload, tokens
from app.models.copilot import CopilotInvestigation
from app.models.enums import TaskStatus
from app.models.memory import (
    MemoryChunk,
    MemoryFeedback,
    MemoryLearningEvent,
    MemoryRecord,
    MemoryVersion,
)
from app.models.people import Employee
from app.models.platform import WorkflowRun
from app.repositories.memory import (
    MemoryChunkRepository,
    MemoryFeedbackRepository,
    MemoryLearningEventRepository,
    MemoryRecordRepository,
    MemoryVersionRepository,
)
from app.repositories.people import EmployeeRepository
from app.schemas.memory import (
    MemoryFeedbackCreate,
    MemoryLearningEventCreate,
    MemoryRecordCreate,
    MemoryRecordUpdate,
)
from app.services.operations import AuditService
from app.services.permissions import MEMORY_MANAGE, MEMORY_READ
from app.services.validation import (
    require_department,
    require_document,
    require_knowledge_record,
    require_task,
    require_user,
)

logger = logging.getLogger(__name__)

_PAGE_RE = re.compile(r"\[page\s+(\d+)\]", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")
_STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "how",
    "this",
    "that",
    "from",
    "have",
    "has",
    "was",
    "were",
    "are",
    "can",
    "could",
    "should",
    "would",
    "about",
    "please",
    "show",
    "tell",
    "give",
    "into",
    "over",
    "under",
    "after",
    "before",
    "today",
    "yesterday",
    "last",
    "next",
}
_SOURCE_RANK = {
    "document": 0.10,
    "knowledge": 0.12,
    "task": 0.08,
    "investigation": 0.05,
    "workflow": 0.05,
    "connector": 0.06,
    "manual": 0.04,
}
_VERIFICATION_RANK = {
    MemoryVerificationStatus.VERIFIED.value: 0.10,
    MemoryVerificationStatus.UNVERIFIED.value: 0.0,
    MemoryVerificationStatus.OUTDATED.value: -0.05,
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _content_hash(text: str) -> str:
    normalised = " ".join((text or "").lower().split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def _query_terms(query: str) -> list[str]:
    seen: list[str] = []
    for word in _WORD_RE.findall((query or "").lower()):
        if word in _STOP_WORDS or word in seen:
            continue
        seen.append(word)
    return seen[:12]


def _normalise_tags(tags: list[str] | None) -> list[str]:
    result: list[str] = []
    for tag in tags or []:
        cleaned = str(tag).strip()[:80]
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result[:50]


def _chunks(text: str, size: int, overlap: int) -> list[tuple[str, str | None]]:
    """Split text into bounded chunks while retaining page or section labels."""
    text = (text or "").strip()
    if not text:
        return []
    blocks: list[tuple[str | None, str]] = []
    matches = list(_PAGE_RE.finditer(text))
    if matches:
        for index, match in enumerate(matches):
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if body:
                blocks.append((f"page {match.group(1)}", body))
    else:
        for index, paragraph in enumerate(re.split(r"\n\s*\n", text)):
            paragraph = paragraph.strip()
            if paragraph:
                blocks.append((f"section {index + 1}", paragraph))
    chunks: list[tuple[str, str | None]] = []
    for section, block in blocks:
        start = 0
        while start < len(block):
            end = min(len(block), start + size)
            if end < len(block):
                boundary = max(block.rfind("\n", start, end), block.rfind(". ", start, end))
                if boundary > start + size // 2:
                    end = boundary + 1
            piece = block[start:end].strip()
            if piece:
                chunks.append((piece, section))
            if end >= len(block):
                break
            start = max(end - overlap, start + 1)
    return chunks


class MemoryService:
    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.records = MemoryRecordRepository(session)
        self.chunks = MemoryChunkRepository(session)
        self.versions = MemoryVersionRepository(session)
        self.feedback_repo = MemoryFeedbackRepository(session)
        self.learning = MemoryLearningEventRepository(session)
        self.employees = EmployeeRepository(session)
        self.embedder = EmbeddingService(session, self.settings)
        self.audit = AuditService(session)

    def _validate_type(self, value: str, allowed: frozenset[str], label: str) -> str:
        if value not in allowed:
            raise BadRequestError(f"The selected {label} is not supported.")
        return value

    async def _employee(self, *, organization_id: str, user_id: str) -> Employee | None:
        return await self.employees.get_by_user_id(organization_id=organization_id, user_id=user_id)

    async def _access_clause(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> Any:
        if MEMORY_MANAGE in permissions:
            return MemoryRecord.organization_id == organization_id
        employee = await self._employee(organization_id=organization_id, user_id=user_id)
        department_id = employee.department_id if employee else None
        clauses = [MemoryRecord.access_scope == MemoryAccessScope.ORGANIZATION.value]
        if department_id:
            clauses.append(
                and_(
                    MemoryRecord.access_scope == MemoryAccessScope.DEPARTMENT.value,
                    MemoryRecord.department_id == department_id,
                )
            )
        clauses.append(
            and_(
                MemoryRecord.access_scope == MemoryAccessScope.PRIVATE.value,
                MemoryRecord.owner_user_id == user_id,
            )
        )
        return and_(MemoryRecord.organization_id == organization_id, or_(*clauses))

    async def _can_read(
        self,
        *,
        record: MemoryRecord,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> bool:
        if MEMORY_MANAGE in permissions:
            return True
        if record.access_scope == MemoryAccessScope.ORGANIZATION.value:
            return True
        if record.access_scope == MemoryAccessScope.PRIVATE.value:
            return record.owner_user_id == user_id
        if record.access_scope == MemoryAccessScope.DEPARTMENT.value:
            employee = await self._employee(organization_id=record.organization_id, user_id=user_id)
            return bool(employee and employee.department_id == record.department_id)
        return False

    async def _get_visible(
        self,
        *,
        organization_id: str,
        record_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> MemoryRecord:
        record = await self.records.get(organization_id=organization_id, entity_id=record_id)
        if record is None or not await self._can_read(
            record=record, user_id=user_id, permissions=permissions
        ):
            raise NotFoundError("The memory record was not found.")
        return record

    async def _validate_references(
        self,
        *,
        organization_id: str,
        department_id: str | None,
        owner_user_id: str | None,
        document_id: str | None,
        knowledge_record_id: str | None,
        access_scope: str,
    ) -> None:
        if access_scope == MemoryAccessScope.DEPARTMENT.value and not department_id:
            raise BadRequestError("A department-scoped memory record requires a department.")
        await require_department(
            self.session, organization_id=organization_id, department_id=department_id
        )
        await require_user(self.session, organization_id=organization_id, user_id=owner_user_id)
        await require_document(
            self.session, organization_id=organization_id, document_id=document_id
        )
        await require_knowledge_record(
            self.session, organization_id=organization_id, record_id=knowledge_record_id
        )

    def _check_content_size(self, content: str) -> str:
        cleaned = content.strip()
        if not cleaned:
            raise BadRequestError("Memory content is required.")
        if len(cleaned) > self.settings.memory_max_content_chars:
            raise BadRequestError(
                "Memory content exceeds the "
                f"{self.settings.memory_max_content_chars} character limit."
            )
        return cleaned

    async def _snapshot(
        self,
        record: MemoryRecord,
        *,
        user_id: str | None,
        reason: str | None = None,
    ) -> MemoryVersion:
        return await self.versions.add(
            MemoryVersion(
                organization_id=record.organization_id,
                memory_record_id=record.id,
                version=record.version,
                title=record.title,
                content=record.content,
                summary=record.summary,
                source_reference=record.source_reference,
                change_reason=reason,
                created_by_user_id=user_id,
                metadata_json={
                    "memory_type": record.memory_type,
                    "source": record.source,
                    "source_id": record.source_id,
                    "verification_status": record.verification_status,
                },
            )
        )

    async def _index(
        self,
        record: MemoryRecord,
        *,
        user_id: str | None,
    ) -> tuple[int, str]:
        await self.chunks.delete_for_record(
            organization_id=record.organization_id, memory_record_id=record.id
        )
        pieces = _chunks(
            record.content,
            self.settings.memory_chunk_chars,
            self.settings.memory_chunk_overlap_chars,
        )[: self.settings.memory_max_chunks_per_record]
        if not pieces:
            await self.session.refresh(record)
            return 0, "empty"
        texts = [piece for piece, _section in pieces]
        vectors, model = await self.embedder.embed(
            organization_id=record.organization_id,
            texts=texts,
            user_id=user_id,
        )
        for index, ((piece, section), vector) in enumerate(zip(pieces, vectors, strict=False)):
            await self.chunks.add(
                MemoryChunk(
                    organization_id=record.organization_id,
                    memory_record_id=record.id,
                    chunk_index=index,
                    content=piece,
                    content_hash=_content_hash(piece),
                    token_count=len(tokens(piece)),
                    embedding=embedding_payload(vector),
                    embedding_model=model,
                    section=section,
                    source_reference=record.source_reference,
                    metadata_json={
                        "source": record.source,
                        "source_id": record.source_id,
                        "memory_type": record.memory_type,
                    },
                )
            )
        metadata = dict(record.metadata_json or {})
        metadata["embedding_model"] = model
        metadata["chunk_count"] = len(pieces)
        record.metadata_json = metadata
        await self.session.flush()
        await self.session.refresh(record)
        return len(pieces), model

    async def _audit(
        self,
        *,
        organization_id: str,
        action: str,
        record: MemoryRecord | None = None,
        actor_user_id: str | None,
        after: dict[str, Any] | None = None,
    ) -> None:
        await self.audit.record(
            organization_id=organization_id,
            action=action,
            entity_type="memory_record",
            entity_id=record.id if record else None,
            actor_user_id=actor_user_id,
            after=after,
        )

    def to_read(
        self,
        record: MemoryRecord,
        *,
        chunk_count: int = 0,
        feedback_count: int = 0,
    ) -> dict[str, Any]:
        return {
            "id": record.id,
            "organization_id": record.organization_id,
            "memory_type": record.memory_type,
            "title": record.title,
            "content": record.content,
            "summary": record.summary,
            "source": record.source,
            "source_id": record.source_id,
            "source_reference": record.source_reference,
            "document_id": record.document_id,
            "knowledge_record_id": record.knowledge_record_id,
            "access_scope": record.access_scope,
            "department_id": record.department_id,
            "owner_user_id": record.owner_user_id,
            "created_by_user_id": record.created_by_user_id,
            "verified_by_user_id": record.verified_by_user_id,
            "verification_status": record.verification_status,
            "verification_note": record.verification_note,
            "is_ai_generated": record.is_ai_generated,
            "version": record.version,
            "content_hash": record.content_hash,
            "duplicate_of_id": record.duplicate_of_id,
            "tags": record.tags or [],
            "metadata_json": record.metadata_json or {},
            "retention_until": record.retention_until,
            "last_verified_at": record.last_verified_at,
            "chunk_count": chunk_count,
            "feedback_count": feedback_count,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }

    def to_version_read(self, version: MemoryVersion) -> dict[str, Any]:
        return {
            "id": version.id,
            "version": version.version,
            "title": version.title,
            "content": version.content,
            "summary": version.summary,
            "source_reference": version.source_reference,
            "change_reason": version.change_reason,
            "created_by_user_id": version.created_by_user_id,
            "created_at": version.created_at,
        }

    def to_feedback_read(self, item: MemoryFeedback) -> dict[str, Any]:
        return {
            "id": item.id,
            "memory_record_id": item.memory_record_id,
            "user_id": item.user_id,
            "feedback_type": item.feedback_type,
            "note": item.note,
            "corrected_title": item.corrected_title,
            "corrected_content": item.corrected_content,
            "corrected_summary": item.corrected_summary,
            "status": item.status,
            "metadata_json": item.metadata_json or {},
            "created_at": item.created_at,
        }

    def to_chunk_read(self, item: MemoryChunk) -> dict[str, Any]:
        return {
            "id": item.id,
            "chunk_index": item.chunk_index,
            "content": item.content,
            "token_count": item.token_count,
            "embedding_model": item.embedding_model,
            "section": item.section,
            "source_reference": item.source_reference,
            "metadata_json": item.metadata_json or {},
            "created_at": item.created_at,
        }

    def to_learning_read(self, item: MemoryLearningEvent) -> dict[str, Any]:
        return {
            "id": item.id,
            "memory_record_id": item.memory_record_id,
            "event_type": item.event_type,
            "outcome": item.outcome,
            "details_json": item.details_json or {},
            "source": item.source,
            "source_id": item.source_id,
            "created_by_user_id": item.created_by_user_id,
            "created_at": item.created_at,
        }

    async def create(
        self,
        *,
        organization_id: str,
        payload: MemoryRecordCreate,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> tuple[MemoryRecord, bool, int, str]:
        self._validate_type(payload.memory_type.value, MEMORY_TYPES, "memory type")
        self._validate_type(payload.access_scope.value, ACCESS_SCOPES, "access scope")
        self._validate_type(
            payload.verification_status.value, VERIFICATION_STATUSES, "verification status"
        )
        content = self._check_content_size(payload.content)
        owner_user_id = payload.owner_user_id
        if payload.access_scope == MemoryAccessScope.PRIVATE and not owner_user_id:
            owner_user_id = actor_user_id
        await self._validate_references(
            organization_id=organization_id,
            department_id=payload.department_id,
            owner_user_id=owner_user_id,
            document_id=payload.document_id,
            knowledge_record_id=payload.knowledge_record_id,
            access_scope=payload.access_scope.value,
        )
        if payload.source_id:
            existing = await self.records.get_by_source(
                organization_id=organization_id,
                source=payload.source,
                source_id=payload.source_id,
            )
            if existing is not None and await self._can_read(
                record=existing, user_id=actor_user_id, permissions=permissions
            ):
                metadata = existing.metadata_json or {}
                return (
                    existing,
                    True,
                    int(metadata.get("chunk_count", 0)),
                    str(metadata.get("embedding_model", "existing")),
                )
        content_hash = _content_hash(content)
        existing = await self.records.get_by_content_hash(
            organization_id=organization_id, content_hash=content_hash
        )
        if existing is not None and await self._can_read(
            record=existing, user_id=actor_user_id, permissions=permissions
        ):
            metadata = existing.metadata_json or {}
            return (
                existing,
                True,
                int(metadata.get("chunk_count", 0)),
                str(metadata.get("embedding_model", "existing")),
            )
        verification_status = payload.verification_status.value
        if payload.is_ai_generated:
            verification_status = MemoryVerificationStatus.UNVERIFIED.value
        record = await self.records.add(
            MemoryRecord(
                organization_id=organization_id,
                memory_type=payload.memory_type.value,
                title=payload.title.strip()[:255],
                content=content,
                summary=(payload.summary or "").strip() or None,
                source=payload.source,
                source_id=payload.source_id,
                source_reference=payload.source_reference,
                document_id=payload.document_id,
                knowledge_record_id=payload.knowledge_record_id,
                access_scope=payload.access_scope.value,
                department_id=payload.department_id,
                owner_user_id=owner_user_id,
                created_by_user_id=actor_user_id,
                verification_status=verification_status,
                verification_note=payload.verification_note,
                is_ai_generated=payload.is_ai_generated,
                content_hash=content_hash,
                tags=_normalise_tags(payload.tags),
                metadata_json=dict(payload.metadata_json or {}),
                retention_until=payload.retention_until,
                last_verified_at=(
                    _now()
                    if verification_status == MemoryVerificationStatus.VERIFIED.value
                    else None
                ),
                verified_by_user_id=(
                    actor_user_id
                    if verification_status == MemoryVerificationStatus.VERIFIED.value
                    else None
                ),
            )
        )
        await self._snapshot(record, user_id=actor_user_id, reason="created")
        chunk_count, model = await self._index(record, user_id=actor_user_id)
        await self._audit(
            organization_id=organization_id,
            action="memory.record.created",
            record=record,
            actor_user_id=actor_user_id,
            after={
                "memory_type": record.memory_type,
                "source": record.source,
                "access_scope": record.access_scope,
                "verification_status": record.verification_status,
                "chunk_count": chunk_count,
            },
        )
        return record, False, chunk_count, model

    async def update(
        self,
        *,
        organization_id: str,
        record_id: str,
        payload: MemoryRecordUpdate,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> tuple[MemoryRecord, int, str]:
        record = await self._get_visible(
            organization_id=organization_id,
            record_id=record_id,
            user_id=actor_user_id,
            permissions=permissions,
        )
        values = payload.model_dump(exclude_unset=True)
        reason = values.pop("change_reason", None)
        content_changed = "content" in values and values["content"] is not None
        if content_changed:
            values["content"] = self._check_content_size(values["content"])
            values["content_hash"] = _content_hash(values["content"])
        if "title" in values and values["title"] is not None:
            values["title"] = values["title"].strip()[:255]
        if "tags" in values and values["tags"] is not None:
            values["tags"] = _normalise_tags(values["tags"])
        if "metadata_json" in values and values["metadata_json"] is not None:
            values["metadata_json"] = {
                **(record.metadata_json or {}),
                **values["metadata_json"],
            }
        access_scope = _value(values.get("access_scope", record.access_scope))
        department_id = values.get("department_id", record.department_id)
        owner_user_id = values.get("owner_user_id", record.owner_user_id)
        await self._validate_references(
            organization_id=organization_id,
            department_id=department_id,
            owner_user_id=owner_user_id,
            document_id=record.document_id,
            knowledge_record_id=record.knowledge_record_id,
            access_scope=access_scope,
        )
        if access_scope == MemoryAccessScope.PRIVATE.value and not owner_user_id:
            values["owner_user_id"] = actor_user_id
        values["access_scope"] = access_scope
        values["version"] = record.version + 1
        if _value(values.get("verification_status")) == MemoryVerificationStatus.VERIFIED.value:
            values["verified_by_user_id"] = actor_user_id
            values["last_verified_at"] = _now()
        record = await self.records.update(record, values)
        await self._snapshot(record, user_id=actor_user_id, reason=reason or "updated")
        chunk_count = int((record.metadata_json or {}).get("chunk_count", 0))
        model = str((record.metadata_json or {}).get("embedding_model", "existing"))
        if content_changed:
            chunk_count, model = await self._index(record, user_id=actor_user_id)
        await self._audit(
            organization_id=organization_id,
            action="memory.record.updated",
            record=record,
            actor_user_id=actor_user_id,
            after={"version": record.version, "content_changed": content_changed},
        )
        return record, chunk_count, model

    async def delete(
        self,
        *,
        organization_id: str,
        record_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> None:
        record = await self._get_visible(
            organization_id=organization_id,
            record_id=record_id,
            user_id=actor_user_id,
            permissions=permissions,
        )
        await self.records.soft_delete(record)
        await self._audit(
            organization_id=organization_id,
            action="memory.record.deleted",
            record=record,
            actor_user_id=actor_user_id,
            after={"title": record.title},
        )

    async def feedback(
        self,
        *,
        organization_id: str,
        record_id: str,
        payload: MemoryFeedbackCreate,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> MemoryFeedback:
        self._validate_type(payload.feedback_type.value, FEEDBACK_TYPES, "feedback type")
        record = await self._get_visible(
            organization_id=organization_id,
            record_id=record_id,
            user_id=actor_user_id,
            permissions=permissions,
        )
        item = await self.feedback_repo.add(
            MemoryFeedback(
                organization_id=organization_id,
                memory_record_id=record.id,
                user_id=actor_user_id,
                feedback_type=payload.feedback_type.value,
                note=payload.note,
                corrected_title=payload.corrected_title,
                corrected_content=payload.corrected_content,
                corrected_summary=payload.corrected_summary,
                status="open",
                metadata_json={"previous_verification_status": record.verification_status},
            )
        )
        if payload.feedback_type == MemoryFeedbackType.CONFIRM:
            record.verification_status = MemoryVerificationStatus.VERIFIED.value
            record.verified_by_user_id = actor_user_id
            record.last_verified_at = _now()
            item.status = "applied"
        elif payload.feedback_type == MemoryFeedbackType.CORRECT:
            corrected_content = self._check_content_size(payload.corrected_content or "")
            record.title = (payload.corrected_title or record.title).strip()[:255]
            record.content = corrected_content
            record.summary = payload.corrected_summary or record.summary
            record.content_hash = _content_hash(corrected_content)
            record.version += 1
            record.verification_status = MemoryVerificationStatus.VERIFIED.value
            record.verified_by_user_id = actor_user_id
            record.last_verified_at = _now()
            record.verification_note = payload.note
            await self.session.flush()
            await self._snapshot(record, user_id=actor_user_id, reason="employee correction")
            await self._index(record, user_id=actor_user_id)
            item.status = "applied"
            await self._record_learning(
                organization_id=organization_id,
                record_id=record.id,
                event_type=MemoryLearningEventType.EMPLOYEE_CORRECTION,
                outcome="corrected",
                details={"feedback_id": item.id, "version": record.version},
                actor_user_id=actor_user_id,
            )
        elif payload.feedback_type == MemoryFeedbackType.OUTDATED:
            record.verification_status = MemoryVerificationStatus.OUTDATED.value
            item.status = "applied"
        elif payload.feedback_type == MemoryFeedbackType.INCORRECT:
            record.verification_status = MemoryVerificationStatus.INCORRECT.value
            item.status = "applied"
        await self.session.flush()
        await self._audit(
            organization_id=organization_id,
            action=f"memory.feedback.{payload.feedback_type.value}",
            record=record,
            actor_user_id=actor_user_id,
            after={"feedback_id": item.id, "verification_status": record.verification_status},
        )
        return item

    async def list_records(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        memory_type: str | None = None,
        verification_status: str | None = None,
        source: str | None = None,
        access_scope: str | None = None,
        tag: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MemoryRecord]:
        if MEMORY_READ not in permissions:
            raise ForbiddenError("You do not have permission to read organizational memory.")
        if memory_type:
            self._validate_type(memory_type, MEMORY_TYPES, "memory type")
        if verification_status:
            self._validate_type(verification_status, VERIFICATION_STATUSES, "verification status")
        if access_scope:
            self._validate_type(access_scope, ACCESS_SCOPES, "access scope")
        conditions = [
            await self._access_clause(
                organization_id=organization_id, user_id=user_id, permissions=permissions
            ),
            MemoryRecord.deleted_at.is_(None),
            MemoryRecord.duplicate_of_id.is_(None),
        ]
        if memory_type:
            conditions.append(MemoryRecord.memory_type == memory_type)
        if verification_status:
            conditions.append(MemoryRecord.verification_status == verification_status)
        if source:
            conditions.append(MemoryRecord.source == source)
        if access_scope:
            conditions.append(MemoryRecord.access_scope == access_scope)
        stmt = (
            select(MemoryRecord)
            .where(*conditions)
            .order_by(MemoryRecord.updated_at.desc())
            .limit(min(max(limit * (4 if tag else 1), 1), 500))
            .offset(max(offset, 0))
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        if tag:
            rows = [row for row in rows if tag in (row.tags or [])][:limit]
        return rows

    async def get_detail(
        self,
        *,
        organization_id: str,
        record_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> dict[str, Any]:
        record = await self._get_visible(
            organization_id=organization_id,
            record_id=record_id,
            user_id=user_id,
            permissions=permissions,
        )
        versions = await self.versions.list_for_record(
            organization_id=organization_id, memory_record_id=record.id
        )
        feedback = await self.feedback_repo.list_for_record(
            organization_id=organization_id, memory_record_id=record.id
        )
        chunks = await self.chunks.list_for_record(
            organization_id=organization_id, memory_record_id=record.id
        )
        learning = await self.learning.list_for_record(
            organization_id=organization_id, memory_record_id=record.id
        )
        result = self.to_read(record, chunk_count=len(chunks), feedback_count=len(feedback))
        result.update(
            {
                "versions": [self.to_version_read(item) for item in versions],
                "feedback": [self.to_feedback_read(item) for item in feedback],
                "chunks": [self.to_chunk_read(item) for item in chunks],
                "learning_events": [self.to_learning_read(item) for item in learning],
            }
        )
        return result

    async def search(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        query: str,
        mode: MemorySearchMode = MemorySearchMode.HYBRID,
        memory_types: list[str] | None = None,
        verification_statuses: list[str] | None = None,
        source: str | None = None,
        access_scope: str | None = None,
        tag: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        if MEMORY_READ not in permissions:
            raise ForbiddenError("You do not have permission to read organizational memory.")
        mode_value = _value(mode)
        self._validate_type(mode_value, SEARCH_MODES, "search mode")
        for item in memory_types or []:
            self._validate_type(item, MEMORY_TYPES, "memory type")
        for item in verification_statuses or []:
            self._validate_type(item, VERIFICATION_STATUSES, "verification status")
        if access_scope:
            self._validate_type(access_scope, ACCESS_SCOPES, "access scope")
        statuses = verification_statuses or [
            MemoryVerificationStatus.VERIFIED.value,
            MemoryVerificationStatus.UNVERIFIED.value,
            MemoryVerificationStatus.OUTDATED.value,
        ]
        conditions = [
            await self._access_clause(
                organization_id=organization_id, user_id=user_id, permissions=permissions
            ),
            MemoryRecord.deleted_at.is_(None),
            MemoryRecord.duplicate_of_id.is_(None),
            MemoryRecord.verification_status.in_(statuses),
            or_(MemoryRecord.retention_until.is_(None), MemoryRecord.retention_until > _now()),
        ]
        if memory_types:
            conditions.append(MemoryRecord.memory_type.in_(memory_types))
        if source:
            conditions.append(MemoryRecord.source == source)
        if access_scope:
            conditions.append(MemoryRecord.access_scope == access_scope)
        stmt = (
            select(MemoryRecord)
            .where(*conditions)
            .order_by(MemoryRecord.updated_at.desc())
            .limit(500)
        )
        records = list((await self.session.execute(stmt)).scalars().all())
        if tag:
            records = [row for row in records if tag in (row.tags or [])]
        if not records:
            return []
        terms = _query_terms(query)
        query_vector: list[float] = []
        query_model = ""
        if (
            mode_value in {MemorySearchMode.SEMANTIC.value, MemorySearchMode.HYBRID.value}
            and query.strip()
        ):
            query_vector, query_model = await self.embedder.embed_query(
                organization_id=organization_id, text=query
            )
        chunk_rows = await self.chunks.list_for_records(
            organization_id=organization_id, memory_record_ids=[row.id for row in records]
        )
        chunks_by_record: dict[str, list[MemoryChunk]] = {}
        for chunk in chunk_rows:
            chunks_by_record.setdefault(chunk.memory_record_id, []).append(chunk)
        results: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        now = _now()
        for record in records:
            candidates = chunks_by_record.get(record.id) or []
            if not candidates:
                candidates = [
                    MemoryChunk(
                        organization_id=record.organization_id,
                        memory_record_id=record.id,
                        chunk_index=0,
                        content=record.content,
                        content_hash=record.content_hash,
                        token_count=len(tokens(record.content)),
                        embedding=None,
                        embedding_model="none",
                        section=None,
                        source_reference=record.source_reference,
                        metadata_json={},
                        created_at=record.created_at,
                        updated_at=record.updated_at,
                    )
                ]
            best: dict[str, Any] | None = None
            for chunk in candidates:
                haystack = (
                    f"{record.title} {record.summary or ''} {chunk.content} "
                    f"{' '.join(record.tags or [])}"
                ).lower()
                keyword_score = 0.0
                if terms:
                    matches = sum(1 for term in terms if term in haystack)
                    keyword_score = matches / len(terms)
                    if any(term in record.title.lower() for term in terms):
                        keyword_score = min(1.0, keyword_score + 0.15)
                semantic_score = 0.0
                if query_vector and chunk.embedding:
                    semantic_score = max(0.0, cosine(query_vector, list(chunk.embedding)))
                if mode_value == MemorySearchMode.KEYWORD.value:
                    base = keyword_score
                elif mode_value == MemorySearchMode.SEMANTIC.value:
                    base = semantic_score
                else:
                    base = 0.55 * semantic_score + 0.45 * keyword_score
                source_rank = _SOURCE_RANK.get(record.source, 0.02)
                verification_rank = _VERIFICATION_RANK.get(record.verification_status, 0.0)
                age_days = max(0.0, (now - record.updated_at).total_seconds() / 86400)
                recency = max(0.0, 0.05 - min(age_days, 365) / 365 * 0.05)
                score = base + source_rank + verification_rank + recency
                if not query.strip():
                    score = 1.0 + source_rank + verification_rank + recency
                if score <= 0:
                    continue
                result = {
                    "record": record,
                    "chunk": chunk.content,
                    "section": chunk.section,
                    "score": round(score, 6),
                    "keyword_score": round(keyword_score, 6),
                    "semantic_score": round(semantic_score, 6),
                    "source_rank": round(source_rank, 6),
                    "citation": f"memory:{record.id}#{chunk.chunk_index}",
                    "mode": mode_value,
                    "embedding_model": query_model or chunk.embedding_model,
                }
                if best is None or result["score"] > best["score"]:
                    best = result
            if best is not None and record.content_hash not in seen_hashes:
                seen_hashes.add(record.content_hash)
                results.append(best)
        results.sort(key=lambda item: item["score"], reverse=True)
        return results[: min(max(limit, 1), self.settings.memory_search_limit)]

    async def context(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        query: str,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        results = await self.search(
            organization_id=organization_id,
            user_id=user_id,
            permissions=permissions,
            query=query,
            mode=MemorySearchMode.HYBRID,
            verification_statuses=[
                MemoryVerificationStatus.VERIFIED.value,
                MemoryVerificationStatus.UNVERIFIED.value,
            ],
            limit=limit or self.settings.memory_context_limit,
        )
        items: list[dict[str, Any]] = []
        total = 0
        for result in results:
            record: MemoryRecord = result["record"]
            excerpt = result["chunk"][: self.settings.memory_context_chars]
            if total + len(excerpt) > self.settings.memory_context_chars:
                break
            total += len(excerpt)
            items.append(
                {
                    "source_type": "memory",
                    "source_id": record.id,
                    "title": record.title,
                    "excerpt": excerpt,
                    "metadata": {
                        "memory_type": record.memory_type,
                        "source": record.source,
                        "source_id": record.source_id,
                        "source_reference": record.source_reference,
                        "verification_status": record.verification_status,
                        "access_scope": record.access_scope,
                        "version": record.version,
                        "section": result["section"],
                        "citation": result["citation"],
                        "score": result["score"],
                        "is_ai_generated": record.is_ai_generated,
                    },
                    "synthetic": False,
                }
            )
        return items

    async def stats(
        self,
        *,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> dict[str, Any]:
        if MEMORY_READ not in permissions:
            raise ForbiddenError("You do not have permission to read organizational memory.")
        access = await self._access_clause(
            organization_id=organization_id, user_id=user_id, permissions=permissions
        )
        base = [
            access,
            MemoryRecord.deleted_at.is_(None),
            MemoryRecord.duplicate_of_id.is_(None),
        ]
        total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(MemoryRecord).where(*base)
                )
            ).scalar_one()
        )
        by_status: dict[str, int] = {}
        for status in MemoryVerificationStatus:
            by_status[status.value] = int(
                (
                    await self.session.execute(
                        select(func.count())
                        .select_from(MemoryRecord)
                        .where(*base, MemoryRecord.verification_status == status.value)
                    )
                ).scalar_one()
            )
        by_type_rows = (
            await self.session.execute(
                select(MemoryRecord.memory_type, func.count())
                .where(*base)
                .group_by(MemoryRecord.memory_type)
            )
        ).all()
        by_source_rows = (
            await self.session.execute(
                select(MemoryRecord.source, func.count()).where(*base).group_by(MemoryRecord.source)
            )
        ).all()
        feedback_open = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(MemoryFeedback)
                    .join(MemoryRecord, MemoryRecord.id == MemoryFeedback.memory_record_id)
                    .where(
                        access,
                        MemoryRecord.deleted_at.is_(None),
                        MemoryRecord.duplicate_of_id.is_(None),
                        MemoryFeedback.status == "open",
                    )
                )
            ).scalar_one()
        )
        return {
            "total": total,
            "verified": by_status.get(MemoryVerificationStatus.VERIFIED.value, 0),
            "unverified": by_status.get(MemoryVerificationStatus.UNVERIFIED.value, 0),
            "outdated": by_status.get(MemoryVerificationStatus.OUTDATED.value, 0),
            "incorrect": by_status.get(MemoryVerificationStatus.INCORRECT.value, 0),
            "feedback_open": feedback_open,
            "by_type": {str(row[0]): int(row[1]) for row in by_type_rows},
            "by_source": {str(row[0]): int(row[1]) for row in by_source_rows},
        }

    async def ingest_document(
        self,
        *,
        organization_id: str,
        document_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
        memory_type: MemoryType = MemoryType.DOCUMENT_REPORT,
        access_scope: MemoryAccessScope = MemoryAccessScope.ORGANIZATION,
        department_id: str | None = None,
        tags: list[str] | None = None,
        source_reference: str | None = None,
        verification_status: MemoryVerificationStatus = MemoryVerificationStatus.UNVERIFIED,
    ) -> tuple[MemoryRecord, bool, int, str]:
        document = await require_document(
            self.session, organization_id=organization_id, document_id=document_id
        )
        if document is None:
            raise NotFoundError("The document was not found.")
        metadata = document.metadata_json or {}
        text = str(metadata.get("extracted_text") or "").strip()
        if not text:
            raise BadRequestError("The document has no extractable text to ingest.")
        payload = MemoryRecordCreate(
            memory_type=memory_type,
            title=document.title,
            content=text,
            summary=f"Ingested {document.document_type} document.",
            source=MemorySourceType.DOCUMENT.value,
            source_id=document.id,
            source_reference=source_reference
            or f"documents:{document.id}:v{metadata.get('version', 1)}",
            access_scope=access_scope,
            department_id=department_id,
            tags=tags or [],
            metadata_json={
                "document_type": document.document_type,
                "mime_type": document.mime_type,
                "checksum": document.checksum,
                "version": metadata.get("version", 1),
                "original_filename": metadata.get("original_filename"),
                "extraction_status": metadata.get("extraction_status"),
                "document_source": document.source,
            },
            verification_status=verification_status,
            is_ai_generated=False,
            document_id=document.id,
        )
        return await self.create(
            organization_id=organization_id,
            payload=payload,
            actor_user_id=actor_user_id,
            permissions=permissions,
        )

    async def ingest_task(
        self,
        *,
        organization_id: str,
        task_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> tuple[MemoryRecord, bool, int, str]:
        task = await require_task(self.session, organization_id=organization_id, task_id=task_id)
        if task is None:
            raise NotFoundError("The task was not found.")
        if task.status != TaskStatus.COMPLETED:
            raise BadRequestError("Only completed task results can be ingested into memory.")
        metadata = task.metadata_json or {}
        ai_generated = bool(metadata.get("created_by_agent_id")) or task.ai_required
        content = "\n\n".join(
            part
            for part in [
                task.title,
                task.description or "",
                json.dumps(metadata, sort_keys=True) if metadata else "",
            ]
            if part
        )
        payload = MemoryRecordCreate(
            memory_type=MemoryType.TASK_HISTORY,
            title=f"Task result · {task.title}"[:255],
            content=content,
            summary=task.description or task.title,
            source=MemorySourceType.TASK.value,
            source_id=task.id,
            source_reference=f"tasks:{task.id}",
            access_scope=MemoryAccessScope.ORGANIZATION,
            tags=[task.category] if task.category else [],
            metadata_json={
                "task_id": task.id,
                "status": task.status.value,
                "priority": task.priority.value,
                "requires_approval": task.requires_approval,
                "ai_required": task.ai_required,
                "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            },
            verification_status=(
                MemoryVerificationStatus.UNVERIFIED
                if ai_generated
                else MemoryVerificationStatus.VERIFIED
            ),
            is_ai_generated=ai_generated,
        )
        return await self.create(
            organization_id=organization_id,
            payload=payload,
            actor_user_id=actor_user_id,
            permissions=permissions,
        )

    async def ingest_investigation(
        self,
        *,
        organization_id: str,
        investigation_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> tuple[MemoryRecord, bool, int, str]:
        stmt = select(CopilotInvestigation).where(
            CopilotInvestigation.organization_id == organization_id,
            CopilotInvestigation.id == investigation_id,
        )
        investigation = (await self.session.execute(stmt)).scalar_one_or_none()
        if investigation is None:
            raise NotFoundError("The investigation was not found.")
        if investigation.user_id != actor_user_id and MEMORY_MANAGE not in permissions:
            raise NotFoundError("The investigation was not found.")
        content = "\n\n".join(
            part
            for part in [
                f"Question: {investigation.question}",
                f"Summary: {investigation.summary}",
                "Facts: " + json.dumps(investigation.observed_facts or [], sort_keys=True),
                "Hypotheses: " + json.dumps(investigation.hypotheses or [], sort_keys=True),
                "Recommended checks: "
                + json.dumps(investigation.recommended_checks or [], sort_keys=True),
                "Limitations: " + json.dumps(investigation.limitations or [], sort_keys=True),
            ]
            if part
        )
        payload = MemoryRecordCreate(
            memory_type=MemoryType.PREVIOUS_INVESTIGATION,
            title=f"Investigation · {investigation.question}"[:255],
            content=content,
            summary=investigation.summary or investigation.question,
            source=MemorySourceType.INVESTIGATION.value,
            source_id=investigation.id,
            source_reference=f"copilot_investigations:{investigation.id}",
            access_scope=MemoryAccessScope.ORGANIZATION,
            tags=[investigation.intent],
            metadata_json={
                "investigation_id": investigation.id,
                "intent": investigation.intent,
                "asset_id": investigation.asset_id,
                "confidence": investigation.confidence,
                "synthetic": investigation.synthetic,
                "source_references": investigation.source_references or [],
            },
            verification_status=MemoryVerificationStatus.UNVERIFIED,
            is_ai_generated=True,
        )
        return await self.create(
            organization_id=organization_id,
            payload=payload,
            actor_user_id=actor_user_id,
            permissions=permissions,
        )

    async def ingest_workflow(
        self,
        *,
        organization_id: str,
        run_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> tuple[MemoryRecord, bool, int, str]:
        run = await self.session.get(WorkflowRun, run_id)
        if run is None or run.organization_id != organization_id:
            raise NotFoundError("The workflow run was not found.")
        content = "\n\n".join(
            part
            for part in [
                f"Workflow run {run.id}",
                f"Status: {run.status}",
                f"Input: {json.dumps(run.input_json or {}, sort_keys=True)}",
                f"Output: {json.dumps(run.output_json or {}, sort_keys=True)}",
                f"Error: {run.error_message or ''}",
            ]
            if part
        )
        payload = MemoryRecordCreate(
            memory_type=MemoryType.WORKFLOW_OUTCOME,
            title=f"Workflow outcome · {run.status}"[:255],
            content=content,
            summary=f"Workflow run {run.id} finished with status {run.status}.",
            source=MemorySourceType.WORKFLOW.value,
            source_id=run.id,
            source_reference=f"workflow_runs:{run.id}",
            access_scope=MemoryAccessScope.ORGANIZATION,
            tags=["workflow", run.status],
            metadata_json={
                "workflow_id": run.workflow_id,
                "status": run.status,
                "trace_id": run.trace_id,
            },
            verification_status=MemoryVerificationStatus.UNVERIFIED,
            is_ai_generated=True,
        )
        return await self.create(
            organization_id=organization_id,
            payload=payload,
            actor_user_id=actor_user_id,
            permissions=permissions,
        )

    async def ingest_knowledge(
        self,
        *,
        organization_id: str,
        record_id: str,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
        memory_type: MemoryType = MemoryType.ORGANIZATIONAL_KNOWLEDGE,
    ) -> tuple[MemoryRecord, bool, int, str]:
        knowledge = await require_knowledge_record(
            self.session, organization_id=organization_id, record_id=record_id
        )
        if knowledge is None:
            raise NotFoundError("The knowledge record was not found.")
        payload = MemoryRecordCreate(
            memory_type=memory_type,
            title=knowledge.title,
            content=knowledge.content,
            summary=knowledge.summary,
            source=MemorySourceType.KNOWLEDGE.value,
            source_id=knowledge.id,
            source_reference=f"knowledge_records:{knowledge.id}:v{knowledge.version}",
            access_scope=MemoryAccessScope.ORGANIZATION,
            tags=knowledge.tags or [],
            metadata_json={
                "knowledge_type": knowledge.knowledge_type,
                "knowledge_status": _value(knowledge.status),
                "version": knowledge.version,
                "document_id": knowledge.document_id,
            },
            verification_status=(
                MemoryVerificationStatus.VERIFIED
                if _value(knowledge.status) == "active"
                else MemoryVerificationStatus.UNVERIFIED
            ),
            is_ai_generated=False,
            knowledge_record_id=knowledge.id,
        )
        return await self.create(
            organization_id=organization_id,
            payload=payload,
            actor_user_id=actor_user_id,
            permissions=permissions,
        )

    async def _record_learning(
        self,
        *,
        organization_id: str,
        record_id: str | None,
        event_type: MemoryLearningEventType,
        outcome: str,
        details: dict[str, Any],
        actor_user_id: str | None,
    ) -> MemoryLearningEvent:
        return await self.learning.add(
            MemoryLearningEvent(
                organization_id=organization_id,
                memory_record_id=record_id,
                event_type=event_type.value,
                outcome=outcome,
                details_json=details,
                source="memory",
                source_id=record_id,
                created_by_user_id=actor_user_id,
            )
        )

    async def add_learning_event(
        self,
        *,
        organization_id: str,
        payload: MemoryLearningEventCreate,
        actor_user_id: str,
    ) -> MemoryLearningEvent:
        self._validate_type(payload.event_type.value, LEARNING_EVENT_TYPES, "learning event")
        if payload.memory_record_id:
            record = await self.records.get(
                organization_id=organization_id, entity_id=payload.memory_record_id
            )
            if record is None:
                raise NotFoundError("The memory record was not found.")
        event = await self.learning.add(
            MemoryLearningEvent(
                organization_id=organization_id,
                memory_record_id=payload.memory_record_id,
                event_type=payload.event_type.value,
                outcome=payload.outcome,
                details_json=dict(payload.details_json or {}),
                source=payload.source,
                source_id=payload.source_id,
                created_by_user_id=actor_user_id,
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action=f"memory.learning.{payload.event_type.value}",
            entity_type="memory_learning_event",
            entity_id=event.id,
            actor_user_id=actor_user_id,
            after={"outcome": event.outcome, "memory_record_id": event.memory_record_id},
        )
        return event
