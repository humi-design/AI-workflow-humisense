"""ORM models.

Importing this package registers every model on ``Base.metadata`` so Alembic
autogeneration can see the complete schema.
"""

from app.models.base import (
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_type,
)
from app.models.collaboration import Conversation, Document, KnowledgeRecord, Message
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
from app.models.operations import AuditEvent, Notification
from app.models.organization import Organization
from app.models.people import Department, Employee
from app.models.user import User
from app.models.work import AIExecution, Approval, Task, WorkItem

__all__ = [
    "AIExecution",
    "Anomaly",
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
    "Employee",
    "IndustrialTag",
    "KnowledgeRecord",
    "Machine",
    "Message",
    "Notification",
    "Organization",
    "Permission",
    "ProductionLine",
    "Recommendation",
    "Role",
    "RolePermission",
    "SensorReading",
    "SoftDeleteMixin",
    "SourceEvent",
    "Task",
    "TimestampMixin",
    "User",
    "UserRole",
    "UUIDPrimaryKeyMixin",
    "WorkItem",
    "enum_type",
]
