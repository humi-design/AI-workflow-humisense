"""Layer 12 organizational memory API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from app.memory.contracts import (
    MemoryAccessScope,
    MemoryFeedbackType,
    MemoryLearningEventType,
    MemorySearchMode,
    MemoryType,
    MemoryVerificationStatus,
)
from app.schemas.common import APIModel


class MemoryRecordCreate(APIModel):
    memory_type: MemoryType
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=2_000_000)
    summary: str | None = Field(default=None, max_length=20_000)
    source: str = Field(default="manual", min_length=1, max_length=80)
    source_id: str | None = Field(default=None, max_length=255)
    source_reference: str | None = Field(default=None, max_length=4000)
    access_scope: MemoryAccessScope = MemoryAccessScope.ORGANIZATION
    department_id: str | None = None
    owner_user_id: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=50)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    verification_status: MemoryVerificationStatus = MemoryVerificationStatus.UNVERIFIED
    verification_note: str | None = Field(default=None, max_length=4000)
    is_ai_generated: bool = False
    document_id: str | None = None
    knowledge_record_id: str | None = None
    retention_until: datetime | None = None

    @model_validator(mode="after")
    def _scope_requires_department(self) -> MemoryRecordCreate:
        if self.access_scope == MemoryAccessScope.DEPARTMENT and not self.department_id:
            raise ValueError("A department-scoped memory record requires department_id.")
        return self


class MemoryRecordUpdate(APIModel):
    memory_type: MemoryType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=2_000_000)
    summary: str | None = Field(default=None, max_length=20_000)
    access_scope: MemoryAccessScope | None = None
    department_id: str | None = None
    tags: list[str] | None = Field(default=None, max_length=50)
    metadata_json: dict[str, Any] | None = None
    verification_status: MemoryVerificationStatus | None = None
    verification_note: str | None = Field(default=None, max_length=4000)
    retention_until: datetime | None = None
    change_reason: str | None = Field(default=None, max_length=255)


class MemoryRecordRead(APIModel):
    id: str
    organization_id: str
    memory_type: MemoryType
    title: str
    content: str
    summary: str | None = None
    source: str
    source_id: str | None = None
    source_reference: str | None = None
    document_id: str | None = None
    knowledge_record_id: str | None = None
    access_scope: MemoryAccessScope
    department_id: str | None = None
    owner_user_id: str | None = None
    created_by_user_id: str | None = None
    verified_by_user_id: str | None = None
    verification_status: MemoryVerificationStatus
    verification_note: str | None = None
    is_ai_generated: bool
    version: int
    content_hash: str
    duplicate_of_id: str | None = None
    tags: list[str]
    metadata_json: dict[str, Any]
    retention_until: datetime | None = None
    last_verified_at: datetime | None = None
    chunk_count: int = 0
    feedback_count: int = 0
    created_at: datetime
    updated_at: datetime


class MemoryChunkRead(APIModel):
    id: str
    chunk_index: int
    content: str
    token_count: int
    embedding_model: str
    section: str | None = None
    source_reference: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class MemoryVersionRead(APIModel):
    id: str
    version: int
    title: str
    content: str
    summary: str | None = None
    source_reference: str | None = None
    change_reason: str | None = None
    created_by_user_id: str | None = None
    created_at: datetime


class MemoryFeedbackCreate(APIModel):
    feedback_type: MemoryFeedbackType
    note: str | None = Field(default=None, max_length=8000)
    corrected_title: str | None = Field(default=None, min_length=1, max_length=255)
    corrected_content: str | None = Field(default=None, min_length=1, max_length=2_000_000)
    corrected_summary: str | None = Field(default=None, max_length=20_000)

    @model_validator(mode="after")
    def _correction_requires_content(self) -> MemoryFeedbackCreate:
        if self.feedback_type == MemoryFeedbackType.CORRECT and not self.corrected_content:
            raise ValueError("A correction requires corrected_content.")
        return self


class MemoryFeedbackRead(APIModel):
    id: str
    memory_record_id: str
    user_id: str | None = None
    feedback_type: MemoryFeedbackType
    note: str | None = None
    corrected_title: str | None = None
    corrected_content: str | None = None
    corrected_summary: str | None = None
    status: str
    metadata_json: dict[str, Any]
    created_at: datetime


class MemoryLearningEventCreate(APIModel):
    event_type: MemoryLearningEventType
    outcome: str = Field(min_length=1, max_length=80)
    memory_record_id: str | None = None
    details_json: dict[str, Any] = Field(default_factory=dict)
    source: str | None = Field(default=None, max_length=80)
    source_id: str | None = Field(default=None, max_length=255)


class MemoryLearningEventRead(APIModel):
    id: str
    memory_record_id: str | None = None
    event_type: MemoryLearningEventType
    outcome: str
    details_json: dict[str, Any]
    source: str | None = None
    source_id: str | None = None
    created_by_user_id: str | None = None
    created_at: datetime


class MemorySearchResultRead(APIModel):
    record: MemoryRecordRead
    chunk: str
    section: str | None = None
    score: float
    keyword_score: float
    semantic_score: float
    source_rank: float
    citation: str
    mode: MemorySearchMode


class MemorySearchResponse(APIModel):
    query: str
    mode: MemorySearchMode
    results: list[MemorySearchResultRead]
    total: int


class MemoryStatsRead(APIModel):
    total: int
    verified: int
    unverified: int
    outdated: int
    incorrect: int
    feedback_open: int
    by_type: dict[str, int]
    by_source: dict[str, int]


class MemoryIngestRead(APIModel):
    record: MemoryRecordRead
    duplicate: bool = False
    chunks: int = 0
    embedding_model: str


class MemoryDetailRead(MemoryRecordRead):
    versions: list[MemoryVersionRead] = Field(default_factory=list)
    feedback: list[MemoryFeedbackRead] = Field(default_factory=list)
    chunks: list[MemoryChunkRead] = Field(default_factory=list)
    learning_events: list[MemoryLearningEventRead] = Field(default_factory=list)
