"""Authorized tool execution for AI workforce runs.

The registry is closed: agents can only call handlers declared here. There is no
raw SQL, shell, filesystem or PLC/SCADA tool. Every write is re-read from the
authoritative table before a step is marked verified.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, ForbiddenError
from app.models.enums import AnomalyStatus, WorkItemPriority, WorkItemStatus
from app.models.platform import AgentDefinition, AgentRun
from app.models.work import Task
from app.repositories.base import utcnow
from app.repositories.collaboration import KnowledgeRecordRepository
from app.repositories.email import EmailOutboxRepository
from app.repositories.industrial import (
    AnomalyRepository,
    IndustrialTagRepository,
    MachineRepository,
    ProductionLineRepository,
)
from app.repositories.operations import NotificationRepository
from app.schemas.work import TaskCreate, WorkItemUpdate
from app.services.email import EmailService
from app.services.memory import MemoryService
from app.services.operations import NotificationService
from app.services.permissions import MEMORY_READ
from app.services.work import TaskService, WorkItemService
from app.workforce.contracts import ToolOutcome
from app.workforce.registry import (
    ALWAYS_DENIED_TOOLS,
    ToolSpec,
    is_always_denied,
    tool_spec,
    validate_tool_arguments,
)


def _now() -> str:
    return utcnow().isoformat()


class ToolExecutor:
    def __init__(
        self,
        session: AsyncSession,
        *,
        settings: Settings,
        organization_id: str,
        user_id: str,
        permissions: set[str] | frozenset[str],
        agent: AgentDefinition,
        run: AgentRun,
    ) -> None:
        self.session = session
        self.settings = settings
        self.organization_id = organization_id
        self.user_id = user_id
        self.permissions = set(permissions)
        self.agent = agent
        self.run = run
        self.prior_outputs: dict[str, Any] = {}
        self.prior_evidence: list[dict[str, Any]] = []
        self.work_items = WorkItemService(session)
        self.tasks = TaskService(session)
        self.notifications = NotificationService(session)
        self.knowledge = KnowledgeRecordRepository(session)
        self.anomalies = AnomalyRepository(session)
        self.tags = IndustrialTagRepository(session)
        self.machines = MachineRepository(session)
        self.lines = ProductionLineRepository(session)
        self.notification_repo = NotificationRepository(session)
        self.outbox = EmailOutboxRepository(session)

    def authorize(self, tool: str) -> ToolSpec:
        if tool in ALWAYS_DENIED_TOOLS or is_always_denied(tool):
            raise ForbiddenError("This tool is permanently denied for agents.")
        spec = tool_spec(tool)
        if spec is None:
            raise BadRequestError("The requested tool is not registered.")
        if tool in (self.agent.denied_tools or []):
            raise ForbiddenError("This tool is denied for the selected agent.")
        if tool not in (self.agent.allowed_tools or []):
            raise ForbiddenError("This tool is not allowed for the selected agent.")
        if spec.required_permission not in (self.agent.permission_scope or []):
            raise ForbiddenError("The agent permission scope does not include this tool.")
        if spec.required_permission not in self.permissions:
            raise ForbiddenError("The caller does not have the permission required by this tool.")
        if spec.consequential and not (self.agent.execution_limits or {}).get(
            "allow_consequential", False
        ):
            raise ForbiddenError("This agent is not permitted to execute consequential actions.")
        return spec

    async def execute(
        self,
        tool: str,
        arguments: dict[str, Any],
        *,
        step_key: str,
        idempotency_key: str | None = None,
    ) -> ToolOutcome:
        spec = self.authorize(tool)
        validate_tool_arguments(spec, arguments)
        handler = getattr(self, f"_tool_{tool}", None)
        if handler is None:
            raise BadRequestError(
                f"The {tool} tool is prepared but has no configured execution adapter."
            )
        return await handler(
            arguments, step_key=step_key, idempotency_key=idempotency_key, spec=spec
        )

    # --- read tools -----------------------------------------------------
    async def _tool_read_work_item(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        item = await self.work_items.get_or_404(
            organization_id=self.organization_id,
            work_item_id=str(arguments.get("work_item_id") or ""),
        )
        output = {
            "work_item_id": item.id,
            "title": item.title,
            "description": item.description,
            "status": item.status.value,
            "priority": item.priority.value,
            "assigned_employee_id": item.assigned_employee_id,
            "task_id": item.task_id,
        }
        return ToolOutcome(
            output=output,
            evidence=[{"type": "work_item", "id": item.id, "title": item.title}],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "work_items", "id": item.id},
            },
        )

    async def _tool_read_task(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        task = await self.tasks.get_or_404(
            organization_id=self.organization_id,
            task_id=str(arguments.get("task_id") or ""),
        )
        output = {
            "task_id": task.id,
            "title": task.title,
            "description": task.description,
            "status": task.status.value,
            "priority": task.priority.value,
            "assigned_employee_id": task.assigned_employee_id,
        }
        return ToolOutcome(
            output=output,
            evidence=[{"type": "task", "id": task.id, "title": task.title}],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "tasks", "id": task.id},
            },
        )

    async def _tool_read_anomalies(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        status = arguments.get("status")
        rows = await self.anomalies.list_filtered(
            organization_id=self.organization_id,
            status=AnomalyStatus(status) if status else None,
            limit=min(int(arguments.get("limit", 25)), 100),
        )
        output = {
            "anomalies": [
                {
                    "id": row.id,
                    "machine_id": row.machine_id,
                    "tag_id": row.tag_id,
                    "type": row.anomaly_type,
                    "severity": row.severity.value,
                    "status": row.status.value,
                    "detected_at": row.detected_at.isoformat() if row.detected_at else None,
                    "description": row.description,
                }
                for row in rows
            ]
        }
        return ToolOutcome(
            output=output,
            evidence=[
                {"type": "anomaly", "id": row.id, "severity": row.severity.value}
                for row in rows[:20]
            ],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "anomalies", "count": len(rows)},
            },
        )

    async def _tool_read_production_summary(
        self, arguments: dict[str, Any], **_: Any
    ) -> ToolOutcome:
        lines = await self.lines.list(organization_id=self.organization_id, limit=100)
        machines = await self.machines.list(organization_id=self.organization_id, limit=500)
        anomalies = await self.anomalies.list_filtered(
            organization_id=self.organization_id,
            status=AnomalyStatus.OPEN,
            limit=100,
        )
        output = {
            "production_lines": len(lines),
            "machines": len(machines),
            "open_anomalies": len(anomalies),
            "critical_anomalies": sum(1 for row in anomalies if row.severity.value == "critical"),
            "high_anomalies": sum(1 for row in anomalies if row.severity.value == "high"),
            "line_names": [line.name for line in lines[:20]],
        }
        return ToolOutcome(
            output=output,
            evidence=[{"type": "production_summary", "open_anomalies": len(anomalies)}],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {
                    "tables": ["production_lines", "machines", "anomalies"],
                },
            },
        )

    async def _tool_read_industrial_tags(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        rows = await self.tags.list(
            organization_id=self.organization_id,
            limit=min(int(arguments.get("limit", 100)), 500),
        )
        output = {
            "tags": [
                {
                    "id": row.id,
                    "tag_key": row.tag_key,
                    "name": row.name,
                    "unit": row.unit,
                    "machine_id": row.machine_id,
                }
                for row in rows
            ]
        }
        return ToolOutcome(
            output=output,
            evidence=[{"type": "industrial_tag", "id": row.id} for row in rows[:20]],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "industrial_tags", "count": len(rows)},
            },
        )

    async def _tool_search_knowledge(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        query = str(arguments.get("query") or "").strip()
        if not query:
            raise BadRequestError("A knowledge search query is required.")
        rows = await self.knowledge.search(
            organization_id=self.organization_id,
            query=query,
            limit=min(int(arguments.get("limit", 5)), 20),
        )
        memory_items: list[dict[str, Any]] = []
        if MEMORY_READ in self.permissions:
            memory_items = await MemoryService(self.session, settings=self.settings).context(
                organization_id=self.organization_id,
                user_id=self.user_id,
                permissions=self.permissions,
                query=query,
                limit=min(int(arguments.get("limit", 5)), 20),
            )
        output = {
            "records": [
                {
                    "id": row.id,
                    "title": row.title,
                    "summary": row.summary or (row.content or "")[:500],
                    "knowledge_type": row.knowledge_type,
                }
                for row in rows
            ],
            "organizational_memory": [
                {
                    "id": item["source_id"],
                    "title": item["title"],
                    "excerpt": item["excerpt"],
                    "memory_type": item["metadata"].get("memory_type"),
                    "verification_status": item["metadata"].get("verification_status"),
                    "source_reference": item["metadata"].get("source_reference"),
                    "citation": item["metadata"].get("citation"),
                }
                for item in memory_items
            ],
        }
        evidence = [
            {
                "type": "memory",
                "id": item["source_id"],
                "title": item["title"],
                "verification_status": item["metadata"].get("verification_status"),
                "citation": item["metadata"].get("citation"),
            }
            for item in memory_items
        ] + [{"type": "knowledge_record", "id": row.id, "title": row.title} for row in rows]
        return ToolOutcome(
            output=output,
            evidence=evidence,
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {
                    "tables": ["memory_records", "knowledge_records"],
                    "memory_count": len(memory_items),
                    "knowledge_count": len(rows),
                },
            },
        )

    async def _tool_summarize_task(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        task = await self.tasks.get_or_404(
            organization_id=self.organization_id,
            task_id=str(arguments.get("task_id") or ""),
        )
        output = {
            "task_id": task.id,
            "title": task.title,
            "description": task.description,
            "status": task.status.value,
            "priority": task.priority.value,
            "summary": f"{task.title} ({task.status.value}, {task.priority.value} priority).",
        }
        return ToolOutcome(
            output=output,
            evidence=[{"type": "task", "id": task.id, "title": task.title}],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "tasks", "id": task.id},
            },
        )

    # --- drafts and analysis -------------------------------------------
    async def _tool_prepare_report(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        title = str(arguments.get("title") or "Operational report")[:255]
        evidence = list(self.prior_evidence) or self._collect_evidence()
        report = {
            "title": title,
            "generated_at": _now(),
            "intent": arguments.get("intent", "general"),
            "sections": [
                {"heading": "Request", "body": self.run.input_text[:4000]},
                {
                    "heading": "Evidence",
                    "body": evidence
                    or ["No evidence records were returned by the authorized tools."],
                },
                {
                    "heading": "Missing information",
                    "body": arguments.get("missing_information") or [],
                },
                {
                    "heading": "Limitations",
                    "body": (
                        "This report is prepared from organization-scoped records. "
                        "It is a draft and does not authorize an external action."
                    ),
                },
            ],
        }
        return ToolOutcome(
            output={"report": report, "markdown": self._report_markdown(report)},
            evidence=evidence,
            verification={
                "status": "verified",
                "method": "structural_validation",
                "checked_at": _now(),
                "details": "Report contains a title, request, evidence and limitations.",
            },
        )

    async def _tool_draft_email(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        subject = " ".join(str(arguments.get("subject") or "").split())
        body = str(arguments.get("body") or "").strip()
        if not subject or not body:
            raise BadRequestError("An email draft requires a subject and body.")
        output = {
            "recipient_email": arguments.get("recipient_email"),
            "subject": subject[:255],
            "body": body[:20000],
            "status": "draft",
        }
        return ToolOutcome(
            output=output,
            evidence=[{"type": "email_draft", "subject": subject[:255]}],
            verification={
                "status": "verified",
                "method": "draft_validation",
                "checked_at": _now(),
                "details": "Draft created; nothing was sent or queued.",
            },
        )

    async def _tool_generate_recommendation(
        self, arguments: dict[str, Any], **_: Any
    ) -> ToolOutcome:
        anomalies = []
        if "industrial.read" in self.permissions:
            anomalies = await self.anomalies.list_filtered(
                organization_id=self.organization_id,
                status=AnomalyStatus.OPEN,
                limit=25,
            )
        recommendations: list[dict[str, Any]] = []
        for anomaly in anomalies[:10]:
            recommendations.append(
                {
                    "action": f"Review the {anomaly.severity.value} {anomaly.anomaly_type} signal.",
                    "rationale": anomaly.description or "Open anomaly requires review.",
                    "risk": "medium",
                    "requires_employee": True,
                    "evidence_id": anomaly.id,
                }
            )
        if not recommendations:
            recommendations.append(
                {
                    "action": (
                        "Continue monitoring and confirm the request with the responsible employee."
                    ),
                    "rationale": "No open industrial anomaly was returned by authorized reads.",
                    "risk": "low",
                    "requires_employee": False,
                    "evidence_id": None,
                }
            )
        output = {"recommendations": recommendations}
        return ToolOutcome(
            output=output,
            evidence=[
                {"type": "anomaly", "id": row.id, "severity": row.severity.value}
                for row in anomalies[:20]
            ],
            verification={
                "status": "verified",
                "method": "evidence_check",
                "checked_at": _now(),
                "details": (
                    "Each recommendation references an evidence record or states no evidence."
                ),
            },
        )

    # --- writes --------------------------------------------------------
    async def _tool_create_task(
        self, arguments: dict[str, Any], *, idempotency_key: str | None = None, **_: Any
    ) -> ToolOutcome:
        key = idempotency_key or f"workforce:{self.run.id}:create_task"
        existing = await self._task_by_idempotency(key)
        if existing is not None:
            task = existing
        else:
            task = await self.tasks.create(
                organization_id=self.organization_id,
                payload=TaskCreate(
                    title=str(arguments.get("title") or "AI workforce follow-up")[:255],
                    description=str(arguments.get("description") or "")[:5000],
                    priority=WorkItemPriority(str(arguments.get("priority") or "normal")),
                    assigned_employee_id=arguments.get("assigned_employee_id"),
                    ai_required=False,
                    metadata_json={
                        "created_by_agent_id": self.agent.id,
                        "workforce_run_id": self.run.id,
                        "workforce_idempotency_key": key,
                    },
                ),
                created_by_user_id=self.user_id,
            )
        verified = await self.tasks.repo.get(
            organization_id=self.organization_id, entity_id=task.id
        )
        return ToolOutcome(
            output={"task_id": task.id, "title": task.title, "status": task.status.value},
            evidence=[{"type": "task", "id": task.id, "title": task.title}],
            verification={
                "status": "verified" if verified is not None else "failed",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "tasks", "id": task.id},
            },
            external_ref=task.id,
        )

    async def _tool_update_work_item(self, arguments: dict[str, Any], **_: Any) -> ToolOutcome:
        work_item_id = str(arguments.get("work_item_id") or "")
        if not work_item_id:
            raise BadRequestError("A work item id is required.")
        values: dict[str, Any] = {}
        if arguments.get("status"):
            values["status"] = WorkItemStatus(str(arguments["status"]))
        if arguments.get("priority"):
            values["priority"] = WorkItemPriority(str(arguments["priority"]))
        if arguments.get("assigned_employee_id") is not None:
            values["assigned_employee_id"] = arguments["assigned_employee_id"]
        if not values:
            raise BadRequestError("No supported work item fields were supplied.")
        item = await self.work_items.update(
            organization_id=self.organization_id,
            work_item_id=work_item_id,
            payload=WorkItemUpdate(**values),
        )
        await self.session.refresh(item)
        return ToolOutcome(
            output={
                "work_item_id": item.id,
                "status": item.status.value,
                "priority": item.priority.value,
                "assigned_employee_id": item.assigned_employee_id,
            },
            evidence=[{"type": "work_item", "id": item.id}],
            verification={
                "status": "verified",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "work_items", "id": item.id},
            },
            external_ref=item.id,
        )

    async def _tool_send_notification(
        self, arguments: dict[str, Any], *, idempotency_key: str | None = None, **_: Any
    ) -> ToolOutcome:
        recipient = str(arguments.get("recipient_user_id") or "")
        if not recipient:
            raise BadRequestError("A notification recipient is required.")
        title = str(arguments.get("title") or "AI workforce notification")[:255]
        records = await self.notifications.notify_users(
            organization_id=self.organization_id,
            recipient_user_ids=[recipient],
            notification_type="workforce_notification",
            title=title,
            body=str(arguments.get("body") or "")[:2000] or None,
            entity_type="agent_run",
            entity_id=self.run.id,
            metadata_json={"agent_id": self.agent.id},
            dedupe_key=idempotency_key or f"workforce:{self.run.id}:{title}",
        )
        if not records:
            raise BadRequestError(
                "The notification recipient is not an active organization member."
            )
        notification = records[0]
        verified = await self.notification_repo.get(
            organization_id=self.organization_id, entity_id=notification.id
        )
        return ToolOutcome(
            output={"notification_id": notification.id, "recipient_user_id": recipient},
            evidence=[{"type": "notification", "id": notification.id}],
            verification={
                "status": "verified" if verified is not None else "failed",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "notifications", "id": notification.id},
            },
            external_ref=notification.id,
        )

    async def _tool_send_external_communication(
        self, arguments: dict[str, Any], *, idempotency_key: str | None = None, **_: Any
    ) -> ToolOutcome:
        recipient = str(arguments.get("recipient_email") or "").strip()
        subject = " ".join(str(arguments.get("subject") or "").split())
        body = str(arguments.get("body") or "").strip()
        if not recipient or "@" not in recipient:
            raise BadRequestError("A valid recipient email is required.")
        if not subject or not body:
            raise BadRequestError("An external message requires a subject and body.")
        key = idempotency_key or f"workforce:{self.run.id}:external_message"
        outbox = await EmailService(self.session, settings=self.settings).enqueue(
            template="workforce_message",
            recipient_email=recipient,
            context={
                "subject": subject[:255],
                "body": body[:20000],
                "organization_name": "your organization",
            },
            idempotency_key=key,
            organization_id=self.organization_id,
            user_id=self.user_id,
        )
        verified = await self.outbox.get_by_idempotency(key)
        return ToolOutcome(
            output={
                "outbox_id": outbox.id,
                "recipient_email": outbox.recipient_email,
                "subject": outbox.subject,
                "status": outbox.status.value,
            },
            evidence=[{"type": "email_outbox", "id": outbox.id}],
            verification={
                "status": "verified" if verified is not None else "failed",
                "method": "read_back",
                "checked_at": _now(),
                "authoritative_record": {"table": "email_outbox", "id": outbox.id},
            },
            external_ref=outbox.id,
        )

    # --- helpers -------------------------------------------------------
    async def _task_by_idempotency(self, key: str) -> Task | None:
        stmt = (
            select(Task)
            .where(
                Task.organization_id == self.organization_id,
                Task.metadata_json["workforce_idempotency_key"].as_string() == key,
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    def _collect_evidence(self) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        for step_key, output in self.prior_outputs.items():
            if not isinstance(output, dict):
                continue
            for item in output.get("evidence", []) or []:
                if isinstance(item, dict):
                    evidence.append({**item, "step_key": step_key})
            for anomaly in output.get("anomalies", []) or []:
                if isinstance(anomaly, dict) and anomaly.get("id"):
                    evidence.append(
                        {
                            "type": "anomaly",
                            "id": anomaly["id"],
                            "severity": anomaly.get("severity"),
                            "step_key": step_key,
                        }
                    )
        deduped: dict[tuple[str, str], dict[str, Any]] = {}
        for item in evidence:
            key = (str(item.get("type")), str(item.get("id")))
            deduped[key] = item
        return list(deduped.values())[:30]

    @staticmethod
    def _report_markdown(report: dict[str, Any]) -> str:
        lines = [f"# {report['title']}", "", f"Generated: {report['generated_at']}", ""]
        for section in report["sections"]:
            lines.append(f"## {section['heading']}")
            body = section["body"]
            if isinstance(body, list):
                lines.extend(f"- {item}" for item in body)
            else:
                lines.append(str(body))
            lines.append("")
        return "\n".join(lines)
