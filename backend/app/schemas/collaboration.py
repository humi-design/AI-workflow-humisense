"""Conversation, message, document and knowledge contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.models.enums import (
    ConversationChannel,
    ConversationStatus,
    DocumentStatus,
    KnowledgeStatus,
    MessageRole,
)
from app.schemas.common import APIModel


class ConversationCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    channel: ConversationChannel = ConversationChannel.INTERNAL
    task_id: str | None = None
    employee_id: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ConversationRead(APIModel):
    id: str
    organization_id: str
    created_by_user_id: str | None = None
    employee_id: str | None = None
    task_id: str | None = None
    title: str
    channel: ConversationChannel
    status: ConversationStatus
    last_message_at: datetime | None = None
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MessageCreate(APIModel):
    role: MessageRole
    content: str = Field(min_length=1)
    token_count: int | None = Field(default=None, ge=0)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class MessageRead(APIModel):
    id: str
    organization_id: str
    conversation_id: str
    sender_user_id: str | None = None
    sender_employee_id: str | None = None
    sequence: int
    role: MessageRole
    content: str
    token_count: int | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class DocumentCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    document_type: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=80)
    source_record_id: str | None = Field(default=None, max_length=255)
    mime_type: str | None = Field(default=None, max_length=120)
    storage_key: str | None = Field(default=None, max_length=512)
    checksum: str | None = Field(default=None, max_length=64)
    size_bytes: int | None = Field(default=None, ge=0)
    status: DocumentStatus = DocumentStatus.PENDING
    work_item_id: str | None = None
    task_id: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class DocumentUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    document_type: str | None = Field(default=None, min_length=1, max_length=80)
    status: DocumentStatus | None = None
    work_item_id: str | None = None
    task_id: str | None = None
    metadata_json: dict[str, Any] | None = None


class DocumentVersionRead(APIModel):
    version: int
    storage_key: str
    checksum: str
    size_bytes: int
    mime_type: str
    original_filename: str
    uploaded_at: datetime
    uploaded_by_user_id: str | None = None


class DocumentRead(APIModel):
    id: str
    organization_id: str
    work_item_id: str | None = None
    task_id: str | None = None
    title: str
    document_type: str
    source: str
    source_record_id: str | None = None
    mime_type: str | None = None
    storage_key: str | None = None
    checksum: str | None = None
    size_bytes: int | None = None
    status: DocumentStatus
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class KnowledgeRecordCreate(APIModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    summary: str | None = None
    knowledge_type: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=80)
    source_record_id: str | None = Field(default=None, max_length=255)
    tags: list[str] = Field(default_factory=list)
    embedding_ref: str | None = Field(default=None, max_length=255)
    checksum: str | None = Field(default=None, max_length=64)
    status: KnowledgeStatus = KnowledgeStatus.DRAFT
    document_id: str | None = None
    work_item_id: str | None = None
    task_id: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class KnowledgeRecordUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1)
    summary: str | None = None
    knowledge_type: str | None = Field(default=None, min_length=1, max_length=80)
    tags: list[str] | None = None
    status: KnowledgeStatus | None = None
    document_id: str | None = None
    work_item_id: str | None = None
    task_id: str | None = None
    metadata_json: dict[str, Any] | None = None


class KnowledgeRecordRead(APIModel):
    id: str
    organization_id: str
    document_id: str | None = None
    work_item_id: str | None = None
    task_id: str | None = None
    title: str
    content: str
    summary: str | None = None
    knowledge_type: str
    source: str
    source_record_id: str | None = None
    tags: list[str]
    embedding_ref: str | None = None
    checksum: str | None = None
    version: int
    status: KnowledgeStatus
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
