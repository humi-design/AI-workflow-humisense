"""Organizational memory contracts and controlled vocabularies."""

from __future__ import annotations

from enum import StrEnum


class MemoryType(StrEnum):
    ORGANIZATIONAL_KNOWLEDGE = "organizational_knowledge"
    INDUSTRIAL_KNOWLEDGE = "industrial_knowledge"
    MACHINE_HISTORY = "machine_history"
    PRODUCTION_HISTORY = "production_history"
    PREVIOUS_INVESTIGATION = "previous_investigation"
    EMPLOYEE_DECISION = "employee_decision"
    APPROVED_RECOMMENDATION = "approved_recommendation"
    TASK_HISTORY = "task_history"
    WORKFLOW_OUTCOME = "workflow_outcome"
    DOCUMENT_REPORT = "document_report"
    OPERATIONAL_PROCEDURE = "operational_procedure"
    BUSINESS_INFORMATION = "business_information"


class MemoryAccessScope(StrEnum):
    ORGANIZATION = "organization"
    DEPARTMENT = "department"
    PRIVATE = "private"


class MemoryVerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    OUTDATED = "outdated"
    INCORRECT = "incorrect"


class MemoryFeedbackType(StrEnum):
    CONFIRM = "confirm"
    CORRECT = "correct"
    OUTDATED = "outdated"
    INCORRECT = "incorrect"
    MISSING_CONTEXT = "missing_context"


class MemoryLearningEventType(StrEnum):
    RECOMMENDATION_OUTCOME = "recommendation_outcome"
    INVESTIGATION_OUTCOME = "investigation_outcome"
    EMPLOYEE_CORRECTION = "employee_correction"
    REPEATED_PATTERN = "repeated_pattern"
    WORKFLOW_OUTCOME = "workflow_outcome"


class MemorySearchMode(StrEnum):
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class MemorySourceType(StrEnum):
    DOCUMENT = "document"
    TASK = "task"
    INVESTIGATION = "investigation"
    WORKFLOW = "workflow"
    CONNECTOR = "connector"
    MANUAL = "manual"
    KNOWLEDGE = "knowledge"


MEMORY_TYPES = frozenset(item.value for item in MemoryType)
ACCESS_SCOPES = frozenset(item.value for item in MemoryAccessScope)
VERIFICATION_STATUSES = frozenset(item.value for item in MemoryVerificationStatus)
FEEDBACK_TYPES = frozenset(item.value for item in MemoryFeedbackType)
LEARNING_EVENT_TYPES = frozenset(item.value for item in MemoryLearningEventType)
SEARCH_MODES = frozenset(item.value for item in MemorySearchMode)
