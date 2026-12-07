"""Copilot action drafts, approval binding and safe execution.

Only local Humisense records are written. No PLC, SCADA or setpoint connector is
called. External email/Teams actions remain unsupported drafts.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.collaboration import Conversation, KnowledgeRecord
from app.models.copilot import CopilotAction
from app.models.enums import (
    ApprovalStatus,
    KnowledgeStatus,
    NotificationStatus,
    TaskStatus,
)
from app.models.operations import Notification
from app.repositories.base import utcnow
from app.repositories.collaboration import KnowledgeRecordRepository
from app.repositories.copilot import CopilotActionRepository, CopilotInvestigationRepository
from app.repositories.membership import MembershipRepository
from app.repositories.work import ApprovalRepository, TaskRepository
from app.schemas.work import (
    ApprovalCreate,
    ApprovalDecision,
    ApprovalResult,
    TaskCommentCreate,
    TaskCreate,
)
from app.services.operations import AuditService
from app.services.permissions import APPROVAL_DECIDE, COPILOT_MANAGE, COPILOT_USE
from app.services.work import ApprovalService, TaskService

logger = logging.getLogger(__name__)

ACTION_TYPES = {
    "maintenance_request",
    "inspection_request",
    "work_order",
    "shift_handover",
    "incident_report",
    "production_issue_summary",
    "quality_investigation",
    "email_draft",
    "teams_message",
    "task_assignment",
    "escalation",
}
SUPPORTED_INTERNAL_TYPES = {
    "maintenance_request",
    "inspection_request",
    "work_order",
    "shift_handover",
    "incident_report",
    "production_issue_summary",
    "quality_investigation",
    "task_assignment",
    "escalation",
}
UNSUPPORTED_EXTERNAL_TYPES = {"email_draft", "teams_message"}
ACTION_STATUSES = {
    "draft",
    "pending_approval",
    "approved",
    "rejected",
    "executing",
    "completed",
    "cancelled",
    "failed",
    "expired",
}


def action_content_hash(action: CopilotAction) -> str:
    payload = {
        "action_type": action.action_type,
        "title": action.title,
        "description": action.description,
        "payload": action.payload_json or {},
        "priority": action.priority,
        "assigned_to_user_id": action.assigned_to_user_id,
        "assigned_team": action.assigned_team,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class CopilotActionService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.actions = CopilotActionRepository(session)
        self.investigations = CopilotInvestigationRepository(session)
        self.approvals = ApprovalRepository(session)
        self.tasks = TaskRepository(session)
        self.memberships = MembershipRepository(session)
        self.knowledge = KnowledgeRecordRepository(session)
        self.audit = AuditService(session)

    async def create(
        self,
        *,
        organization_id: str,
        user_id: str,
        payload: Any,
        permissions: tuple[str, ...],
        request_id: str | None = None,
    ) -> CopilotAction:
        self._require(permissions, COPILOT_USE)
        self._validate_type(payload.action_type)
        await self._validate_assignee(organization_id, payload.assigned_to_user_id)
        await self._validate_investigation(
            organization_id=organization_id, investigation_id=payload.investigation_id
        )
        await self._validate_conversation(
            organization_id=organization_id, conversation_id=payload.conversation_id
        )
        action = CopilotAction(
            organization_id=organization_id,
            conversation_id=payload.conversation_id,
            investigation_id=payload.investigation_id,
            created_by_user_id=user_id,
            action_type=payload.action_type,
            title=payload.title,
            description=payload.description,
            payload_json=payload.payload or {},
            status="draft",
            priority=payload.priority,
            assigned_to_user_id=payload.assigned_to_user_id,
            assigned_team=payload.assigned_team,
            content_hash="",
            expires_at=utcnow() + timedelta(hours=self.settings.copilot_action_expiry_hours),
        )
        action.content_hash = action_content_hash(action)
        action = await self.actions.add(action)
        await self.audit.record(
            organization_id=organization_id,
            action="copilot.action.drafted",
            entity_type="copilot_action",
            entity_id=action.id,
            actor_user_id=user_id,
            after={"action_type": action.action_type, "status": action.status},
            request_id=request_id,
            result="succeeded",
        )
        return action

    async def update(
        self,
        *,
        organization_id: str,
        action_id: str,
        user_id: str,
        payload: Any,
        permissions: tuple[str, ...],
        request_id: str | None = None,
    ) -> CopilotAction:
        self._require(permissions, COPILOT_USE)
        action = await self.get(organization_id=organization_id, action_id=action_id)
        self._require_owner_or_manager(action, user_id, permissions)
        if action.status not in {"draft", "rejected", "failed", "cancelled"}:
            if action.status == "pending_approval":
                await self._invalidate_approval(action, user_id, request_id)
            else:
                raise ConflictError("Only a draft, rejected or failed action can be edited.")
        values = payload.model_dump(exclude_unset=True)
        if "action_type" in values:
            self._validate_type(values["action_type"])
        if "assigned_to_user_id" in values:
            await self._validate_assignee(organization_id, values["assigned_to_user_id"])
        for key, value in values.items():
            if key == "payload":
                action.payload_json = value
            elif hasattr(action, key):
                setattr(action, key, value)
        action.content_hash = action_content_hash(action)
        if action.status in {"rejected", "failed", "cancelled"}:
            action.status = "draft"
            action.rejected_at = None
            action.rejection_reason = None
            action.execution_result = None
        await self.session.flush()
        await self.session.refresh(action)
        await self.audit.record(
            organization_id=organization_id,
            action="copilot.action.edited",
            entity_type="copilot_action",
            entity_id=action.id,
            actor_user_id=user_id,
            after={"status": action.status, "content_hash": action.content_hash},
            request_id=request_id,
            result="succeeded",
        )
        return action

    async def submit(
        self,
        *,
        organization_id: str,
        action_id: str,
        user_id: str,
        permissions: tuple[str, ...],
        request_id: str | None = None,
    ) -> CopilotAction:
        self._require(permissions, COPILOT_USE)
        action = await self.get(organization_id=organization_id, action_id=action_id)
        self._require_owner_or_manager(action, user_id, permissions)
        if action.status != "draft":
            raise ConflictError("Only a draft action can be submitted for approval.")
        if action.expires_at is not None and action.expires_at <= utcnow():
            action.status = "expired"
            await self.session.flush()
            raise ConflictError("The action draft has expired.")
        if action.content_hash != action_content_hash(action):
            action.content_hash = action_content_hash(action)
        task = await TaskService(self.session).create(
            organization_id=organization_id,
            created_by_user_id=user_id,
            payload=TaskCreate(
                title=action.title,
                description=action.description,
                priority=action.priority,
                category="copilot_action",
                requires_approval=True,
                metadata_json={
                    "copilot_action_id": action.id,
                    "action_type": action.action_type,
                },
            ),
        )
        task.status = TaskStatus.ASSIGNED
        await self.session.flush()
        approval = await ApprovalService(self.session).create(
            organization_id=organization_id,
            task_id=task.id,
            requested_by_user_id=user_id,
            payload=ApprovalCreate(
                proposed_action=action.action_type,
                target_type="copilot_action",
                target_id=action.id,
                change_summary=action.description[:2000],
                expires_at=action.expires_at,
                payload={
                    "action_id": action.id,
                    "content_hash": action.content_hash,
                    "action_type": action.action_type,
                    "title": action.title,
                    "description": action.description,
                    "assigned_to_user_id": action.assigned_to_user_id,
                    "assigned_team": action.assigned_team,
                },
            ),
        )
        action.status = "pending_approval"
        action.task_id = task.id
        action.approval_id = approval.id
        await self.session.flush()
        await self.session.refresh(action)
        await self.audit.record(
            organization_id=organization_id,
            action="copilot.action.submitted",
            entity_type="copilot_action",
            entity_id=action.id,
            actor_user_id=user_id,
            after={
                "status": action.status,
                "approval_id": approval.id,
                "content_hash": action.content_hash,
            },
            request_id=request_id,
            result="succeeded",
        )
        return action

    async def decide(
        self,
        *,
        organization_id: str,
        action_id: str,
        user_id: str,
        approve: bool,
        note: str | None,
        permissions: tuple[str, ...],
        request_id: str | None = None,
    ) -> CopilotAction:
        self._require(permissions, APPROVAL_DECIDE)
        action = await self.get(organization_id=organization_id, action_id=action_id)
        if action.status != "pending_approval" or not action.approval_id:
            raise ConflictError("The action is not waiting for approval.")
        approval = await self.approvals.get(
            organization_id=organization_id, entity_id=action.approval_id
        )
        if approval is None or approval.status != ApprovalStatus.PENDING:
            raise ConflictError("The linked approval is not pending.")
        approved_hash = str((approval.payload or {}).get("content_hash") or "")
        if approved_hash != action.content_hash or action_content_hash(action) != approved_hash:
            await self._invalidate_approval(action, user_id, request_id)
            raise ConflictError(
                "The action changed after it was submitted. A new approval is required."
            )
        if action.expires_at is not None and action.expires_at <= utcnow():
            action.status = "expired"
            await self.session.flush()
            raise ConflictError("The action has expired.")
        approval = await ApprovalService(self.session).decide(
            organization_id=organization_id,
            approval_id=approval.id,
            payload=ApprovalDecision(
                status=ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED,
                decision_note=note,
            ),
            decided_by_user_id=user_id,
        )
        if approve:
            action.status = "approved"
            action.approved_by_user_id = user_id
            action.approved_at = utcnow()
        else:
            action.status = "rejected"
            action.rejected_at = utcnow()
            action.rejection_reason = note
        await self.session.flush()
        await self.session.refresh(action)
        await self.audit.record(
            organization_id=organization_id,
            action="copilot.action.approved" if approve else "copilot.action.rejected",
            entity_type="copilot_action",
            entity_id=action.id,
            actor_user_id=user_id,
            after={"status": action.status, "approval_id": approval.id},
            request_id=request_id,
            result="succeeded",
        )
        return action

    async def execute(
        self,
        *,
        organization_id: str,
        action_id: str,
        user_id: str,
        permissions: tuple[str, ...],
        request_id: str | None = None,
    ) -> CopilotAction:
        self._require(permissions, COPILOT_USE)
        action = await self.get(organization_id=organization_id, action_id=action_id)
        if action.status == "completed":
            return action
        if action.status != "approved" or not action.approval_id:
            raise ConflictError("Only an approved action can be executed.")
        if action.expires_at is not None and action.expires_at <= utcnow():
            action.status = "expired"
            await self.session.flush()
            raise ConflictError("The action has expired.")
        approval = await self.approvals.get(
            organization_id=organization_id, entity_id=action.approval_id
        )
        if approval is None or approval.status != ApprovalStatus.APPROVED:
            raise ForbiddenError("The linked approval is not approved.")
        if str((approval.payload or {}).get("content_hash") or "") != action.content_hash:
            raise ConflictError("The approved content no longer matches the action.")
        if action.action_type in UNSUPPORTED_EXTERNAL_TYPES:
            return await self._mark_unsupported(action, user_id, request_id)
        if action.action_type not in SUPPORTED_INTERNAL_TYPES:
            return await self._mark_unsupported(action, user_id, request_id)

        action.status = "executing"
        await self.session.flush()
        try:
            result = await self._execute_internal(
                organization_id=organization_id,
                action=action,
                user_id=user_id,
            )
            action.status = "completed"
            action.execution_result = result
            action.executed_at = utcnow()
            await self.session.flush()
            await self.session.refresh(action)
            await ApprovalService(self.session).record_result(
                organization_id=organization_id,
                approval_id=action.approval_id,
                payload=ApprovalResult(
                    execution_result=result,
                    verification_result={
                        "verified": False,
                        "reason": "Local record created.",
                    },
                ),
            )
            await self.audit.record(
                organization_id=organization_id,
                action="copilot.action.executed",
                entity_type="copilot_action",
                entity_id=action.id,
                actor_user_id=user_id,
                after={"status": action.status, "result": result},
                request_id=request_id,
                result="succeeded",
            )
            return action
        except Exception as exc:  # noqa: BLE001 - execution failure must be recorded
            action.status = "failed"
            action.execution_result = {
                "status": "failed",
                "reason": type(exc).__name__,
                "message": str(exc)[:1000],
            }
            await self.session.flush()
            await self.audit.record(
                organization_id=organization_id,
                action="copilot.action.execution_failed",
                entity_type="copilot_action",
                entity_id=action.id,
                actor_user_id=user_id,
                after={"status": action.status},
                request_id=request_id,
                result="failed",
            )
            return action

    async def get(self, *, organization_id: str, action_id: str) -> CopilotAction:
        action = await self.actions.get(organization_id=organization_id, entity_id=action_id)
        if action is None:
            raise NotFoundError("The Copilot action was not found.")
        if (
            action.expires_at is not None
            and action.expires_at <= utcnow()
            and action.status
            in {
                "draft",
                "pending_approval",
                "approved",
            }
        ):
            action.status = "expired"
            await self.session.flush()
        return action

    async def list(
        self,
        *,
        organization_id: str,
        user_id: str,
        include_organization: bool = False,
        include_pending_approvals: bool = False,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CopilotAction]:
        return await self.actions.list_filtered(
            organization_id=organization_id,
            user_id=None if include_organization else user_id,
            status=status,
            include_pending_approvals=include_pending_approvals,
            limit=limit,
            offset=offset,
        )

    async def _execute_internal(
        self, *, organization_id: str, action: CopilotAction, user_id: str
    ) -> dict[str, Any]:
        if action.task_id:
            task = await self.tasks.get(organization_id=organization_id, entity_id=action.task_id)
            if task is not None:
                task_service = TaskService(self.session)
                if task.status == TaskStatus.APPROVED:
                    await task_service._transition(task, TaskStatus.EXECUTING)
                elif task.status not in {TaskStatus.EXECUTING, TaskStatus.COMPLETED}:
                    raise ConflictError("The linked task is not in an executable state.")
                await task_service.add_comment(
                    organization_id=organization_id,
                    task_id=task.id,
                    author_user_id=user_id,
                    payload=TaskCommentCreate(
                        body=(
                            f"Copilot action {action.action_type} executed. "
                            f"Content hash {action.content_hash}."
                        )
                    ),
                )
                if task.status != TaskStatus.COMPLETED:
                    await task_service._transition(task, TaskStatus.COMPLETED)
        result: dict[str, Any] = {
            "status": "completed",
            "execution_type": "internal_record",
            "task_id": action.task_id,
        }
        if action.action_type in {"shift_handover", "incident_report", "production_issue_summary"}:
            record = await self.knowledge.add(
                KnowledgeRecord(
                    organization_id=organization_id,
                    title=action.title,
                    content=action.description,
                    summary=action.description[:1000],
                    knowledge_type=action.action_type,
                    source="copilot",
                    source_record_id=f"copilot-action-{action.id}",
                    tags=["copilot", action.action_type],
                    status=KnowledgeStatus.ACTIVE,
                    metadata_json={
                        "copilot_action_id": action.id,
                        "investigation_id": action.investigation_id,
                    },
                )
            )
            result["knowledge_record_id"] = record.id
        if action.action_type == "escalation":
            recipient = action.assigned_to_user_id or action.created_by_user_id
            notification = Notification(
                organization_id=organization_id,
                recipient_user_id=recipient,
                notification_type="copilot_escalation",
                title=action.title,
                body=action.description[:4000],
                entity_type="copilot_action",
                entity_id=action.id,
                status=NotificationStatus.UNREAD,
                metadata_json={"investigation_id": action.investigation_id},
            )
            self.session.add(notification)
            await self.session.flush()
            result["notification_id"] = notification.id
        return result

    async def _mark_unsupported(
        self, action: CopilotAction, user_id: str, request_id: str | None
    ) -> CopilotAction:
        action.status = "failed"
        action.execution_result = {
            "status": "unsupported",
            "reason": (
                "No authorized external connector is configured for this action type. "
                "The draft content is preserved for manual handling."
            ),
        }
        await self.session.flush()
        await self.audit.record(
            organization_id=action.organization_id,
            action="copilot.action.unsupported",
            entity_type="copilot_action",
            entity_id=action.id,
            actor_user_id=user_id,
            after={"status": action.status, "action_type": action.action_type},
            request_id=request_id,
            result="blocked",
        )
        return action

    async def _invalidate_approval(
        self, action: CopilotAction, user_id: str, request_id: str | None
    ) -> None:
        if action.approval_id:
            approval = await self.approvals.get(
                organization_id=action.organization_id, entity_id=action.approval_id
            )
            if approval is not None and approval.status == ApprovalStatus.PENDING:
                approval.status = ApprovalStatus.CANCELLED
                approval.decided_by_user_id = user_id
                approval.decided_at = utcnow()
                approval.decision_note = "Invalidated because the action content changed."
            if action.task_id:
                task = await self.tasks.get(
                    organization_id=action.organization_id, entity_id=action.task_id
                )
                if task is not None and task.status not in {
                    TaskStatus.COMPLETED,
                    TaskStatus.REJECTED,
                    TaskStatus.CANCELLED,
                }:
                    task.status = TaskStatus.CANCELLED
        action.status = "draft"
        action.approval_id = None
        action.task_id = None
        action.content_hash = action_content_hash(action)
        await self.session.flush()
        await self.audit.record(
            organization_id=action.organization_id,
            action="copilot.action.approval_invalidated",
            entity_type="copilot_action",
            entity_id=action.id,
            actor_user_id=user_id,
            after={"status": action.status},
            request_id=request_id,
            result="succeeded",
        )

    def _validate_type(self, action_type: str) -> None:
        if action_type not in ACTION_TYPES:
            raise BadRequestError("Unsupported Copilot action type.")

    async def _validate_assignee(self, organization_id: str, user_id: str | None) -> None:
        if not user_id:
            return
        membership = await self.memberships.get_by_org_user(
            organization_id=organization_id, user_id=user_id
        )
        if membership is None:
            raise BadRequestError("The assigned user is not a member of this organization.")

    async def _validate_conversation(
        self, *, organization_id: str, conversation_id: str | None
    ) -> None:
        if not conversation_id:
            return
        conversation = await self.session.get(Conversation, conversation_id)
        if conversation is None or conversation.organization_id != organization_id:
            raise BadRequestError("The linked conversation was not found.")

    async def _validate_investigation(
        self, *, organization_id: str, investigation_id: str | None
    ) -> None:
        if not investigation_id:
            return
        record = await self.investigations.get(
            organization_id=organization_id, entity_id=investigation_id
        )
        if record is None:
            raise BadRequestError("The linked investigation was not found.")

    def _require(self, permissions: tuple[str, ...], permission: str) -> None:
        if permission not in permissions:
            raise ForbiddenError("You do not have permission for this Copilot action.")

    def _require_owner_or_manager(
        self, action: CopilotAction, user_id: str, permissions: tuple[str, ...]
    ) -> None:
        if action.created_by_user_id != user_id and COPILOT_MANAGE not in permissions:
            raise ForbiddenError("You cannot modify another user's Copilot action.")
