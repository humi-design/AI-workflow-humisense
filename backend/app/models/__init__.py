"""ORM models.

Importing this package registers every model on ``Base.metadata`` so Alembic
autogeneration can see the complete schema.
"""

from app.models.auth import (
    AuthSession,
    EmailVerificationToken,
    PasswordResetToken,
    RevokedAccessToken,
)
from app.models.base import (
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.collaboration import Conversation, Document, KnowledgeRecord, Message
from app.models.email import EmailDeliveryLog, EmailOutbox
from app.models.identity import Permission, Role, RolePermission, UserRole
from app.models.industrial import (
    Anomaly,
    IndustrialTag,
    Machine,
    ProductionLine,
    Recommendation,
    SensorReading,
)
from app.models.ingestion import ConnectorDelivery, ConnectorQuarantine, ConnectorRun
from app.models.integration import ConnectedAccount, Connector, SourceEvent
from app.models.membership import OrganizationInvitation, OrganizationMembership
from app.models.operations import AuditEvent, Notification
from app.models.organization import Organization
from app.models.people import Department, Employee
from app.models.security import (
    MfaRecoveryCode,
    OrganizationLifecycleEvent,
    RateLimitBucket,
    SecurityEvent,
    UserMfa,
    WebAuthnChallenge,
    WebAuthnCredential,
)
from app.models.user import User
from app.models.work import AIExecution, Approval, Task, TaskComment, WorkItem

__all__ = [
    "AIExecution",
    "Anomaly",
    "AuthSession",
    "Approval",
    "AuditEvent",
    "ConnectedAccount",
    "Connector",
    "ConnectorDelivery",
    "ConnectorQuarantine",
    "ConnectorRun",
    "Conversation",
    "Department",
    "Document",
    "EmailDeliveryLog",
    "EmailOutbox",
    "EmailVerificationToken",
    "Employee",
    "IndustrialTag",
    "KnowledgeRecord",
    "Machine",
    "Message",
    "MfaRecoveryCode",
    "Notification",
    "Organization",
    "OrganizationLifecycleEvent",
    "OrganizationInvitation",
    "OrganizationMembership",
    "PasswordResetToken",
    "Permission",
    "ProductionLine",
    "Recommendation",
    "RateLimitBucket",
    "RevokedAccessToken",
    "Role",
    "RolePermission",
    "SecurityEvent",
    "SensorReading",
    "SoftDeleteMixin",
    "SourceEvent",
    "Task",
    "TaskComment",
    "TimestampMixin",
    "User",
    "UserMfa",
    "UserRole",
    "WebAuthnChallenge",
    "WebAuthnCredential",
    "UUIDPrimaryKeyMixin",
    "WorkItem",
    "enum_type",
]
