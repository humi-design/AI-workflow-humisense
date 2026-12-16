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
from app.models.canary import (
    CanaryAsset,
    CanaryHealthRecord,
    CanaryLiveSession,
    CanaryMappingEvent,
    CanarySyncState,
    CanaryTag,
)
from app.models.collaboration import Conversation, Document, KnowledgeRecord, Message
from app.models.copilot import (
    CopilotAction,
    CopilotEvidence,
    CopilotInvestigation,
    CopilotKnowledgeLink,
    CopilotRecommendation,
)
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
from app.models.ml import (
    MLCleanedReading,
    MLDataQualityReport,
    MLFeatureDefinition,
    MLFinding,
    MLFindingFeedback,
    MLInferenceLog,
    MLMethodRecommendation,
    MLModelEvaluation,
    MLModelReferenceDistribution,
    MLSuppressedFinding,
    MLTrainingJob,
)
from app.models.operations import AuditEvent, Notification
from app.models.organization import Organization
from app.models.people import Department, Employee
from app.models.platform import (
    AgentDefinition,
    AgentRun,
    AgentRunStep,
    AlertEvent,
    AlertRule,
    LLMProviderConfig,
    LLMUsageEvent,
    MLModel,
    MLPrediction,
    RetentionPolicy,
    RetentionRun,
    TaskRun,
    WorkflowDefinition,
    WorkflowRun,
    WorkflowStepRun,
)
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
from app.models.work import AIExecution, Approval, InboxComment, Task, TaskComment, WorkItem

__all__ = [
    "AIExecution",
    "AgentDefinition",
    "AgentRun",
    "AgentRunStep",
    "AlertEvent",
    "AlertRule",
    "Anomaly",
    "AuthSession",
    "Approval",
    "CanaryAsset",
    "CanaryHealthRecord",
    "CanaryLiveSession",
    "CanaryMappingEvent",
    "CanarySyncState",
    "CanaryTag",
    "AuditEvent",
    "ConnectedAccount",
    "Connector",
    "ConnectorDelivery",
    "ConnectorQuarantine",
    "ConnectorRun",
    "Conversation",
    "CopilotAction",
    "CopilotEvidence",
    "CopilotInvestigation",
    "CopilotKnowledgeLink",
    "CopilotRecommendation",
    "Department",
    "Document",
    "EmailDeliveryLog",
    "EmailOutbox",
    "EmailVerificationToken",
    "Employee",
    "IndustrialTag",
    "InboxComment",
    "KnowledgeRecord",
    "LLMProviderConfig",
    "LLMUsageEvent",
    "Machine",
    "Message",
    "MfaRecoveryCode",
    "MLCleanedReading",
    "MLDataQualityReport",
    "MLFeatureDefinition",
    "MLFinding",
    "MLFindingFeedback",
    "MLInferenceLog",
    "MLMethodRecommendation",
    "MLModelEvaluation",
    "MLModelReferenceDistribution",
    "MLSuppressedFinding",
    "MLTrainingJob",
    "MLModel",
    "MLPrediction",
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
    "RetentionPolicy",
    "RetentionRun",
    "RevokedAccessToken",
    "Role",
    "RolePermission",
    "SecurityEvent",
    "SensorReading",
    "SoftDeleteMixin",
    "SourceEvent",
    "Task",
    "TaskComment",
    "TaskRun",
    "TimestampMixin",
    "User",
    "UserMfa",
    "UserRole",
    "WebAuthnChallenge",
    "WebAuthnCredential",
    "WorkflowDefinition",
    "WorkflowRun",
    "WorkflowStepRun",
    "UUIDPrimaryKeyMixin",
    "WorkItem",
    "enum_type",
]
