"""Domain enums shared by ORM models and API schemas."""

from __future__ import annotations

from enum import StrEnum


class WorkItemStatus(StrEnum):
    NEW = "new"
    TRIAGED = "triaged"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class WorkItemPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class TaskStatus(StrEnum):
    NEW = "new"
    CLASSIFIED = "classified"
    ASSIGNED = "assigned"
    AI_WORKING = "ai_working"
    AI_PARTIALLY_COMPLETED = "ai_partially_completed"
    AI_COMPLETED = "ai_completed"
    EMPLOYEE_REQUIRED = "employee_required"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AIExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class EmploymentStatus(StrEnum):
    ACTIVE = "active"
    ON_LEAVE = "on_leave"
    TERMINATED = "terminated"


class ConnectorType(StrEnum):
    OPCUA = "opcua"
    MQTT = "mqtt"
    REST = "rest"
    ERP = "erp"
    EMAIL = "email"
    TEAMS = "teams"
    SLACK = "slack"
    WHATSAPP_BUSINESS = "whatsapp_business"
    CANARY = "canary"
    CRM = "crm"
    CUSTOM = "custom"
    WEBHOOK = "webhook"
    CSV = "csv"
    OTHER = "other"


class ConnectorStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ERROR = "error"


class ConnectorRunType(StrEnum):
    CSV_UPLOAD = "csv_upload"
    WEBHOOK = "webhook"
    POLL = "poll"
    SYNC = "sync"
    RETRY = "retry"
    TEST = "test"


class ConnectorRunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class ConnectorDeliveryStatus(StrEnum):
    RECEIVED = "received"
    INGESTED = "ingested"
    DUPLICATE = "duplicate"
    QUARANTINED = "quarantined"
    FAILED = "failed"


class ConnectorQuarantineStatus(StrEnum):
    OPEN = "open"
    RETRYING = "retrying"
    RESOLVED = "resolved"
    DISCARDED = "discarded"


class ConnectorHealthStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    ERROR = "error"
    INACTIVE = "inactive"
    NOT_CONFIGURED = "not_configured"
    UNKNOWN = "unknown"


class ConversationChannel(StrEnum):
    INTERNAL = "internal"
    EMAIL = "email"
    CHAT = "chat"
    API = "api"


class ConversationStatus(StrEnum):
    OPEN = "open"
    ARCHIVED = "archived"
    CLOSED = "closed"


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class DocumentStatus(StrEnum):
    PENDING = "pending"
    AVAILABLE = "available"
    FAILED = "failed"


class MachineStatus(StrEnum):
    RUNNING = "running"
    IDLE = "idle"
    MAINTENANCE = "maintenance"
    OFFLINE = "offline"
    FAULT = "fault"


class ProductionLineStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    MAINTENANCE = "maintenance"


class TagDataType(StrEnum):
    NUMERIC = "numeric"
    BOOLEAN = "boolean"
    STRING = "string"
    JSON = "json"


class ReadingQuality(StrEnum):
    GOOD = "good"
    UNCERTAIN = "uncertain"
    BAD = "bad"


class AnomalySeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AnomalyStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class RecommendationStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    IMPLEMENTED = "implemented"
    DISMISSED = "dismissed"


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    AGENT = "agent"


class NotificationStatus(StrEnum):
    UNREAD = "unread"
    READ = "read"
    DISMISSED = "dismissed"


class KnowledgeStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class MembershipStatus(StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


class InvitationStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"
    EXPIRED = "expired"


class AuthSessionStatus(StrEnum):
    ACTIVE = "active"
    REVOKED = "revoked"
    REPLACED = "replaced"
    EXPIRED = "expired"


class EmailOutboxStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    FAILED = "failed"


class EmailDeliveryStatus(StrEnum):
    SENT = "sent"
    FAILED = "failed"


class OrganizationStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"
