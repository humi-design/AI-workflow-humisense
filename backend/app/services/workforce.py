"""Layer 09 AI workforce orchestration.

The service composes the existing agent, task, approval, notification, email and
audit services. Agents never receive database or credential access: they can only
invoke the closed tool registry and every write is verified by reading the
authoritative record back.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import BadRequestError, ConflictError, NotFoundError
from app.models.enums import ActorType, ApprovalStatus, TaskStatus, WorkItemPriority
from app.models.platform import AgentDefinition, AgentRun, AgentRunStep
from app.models.work import Task
from app.repositories.identity import PermissionRepository
from app.repositories.operations import AuditEventRepository
from app.repositories.platform import (
    AgentDefinitionRepository,
    AgentRunRepository,
    AgentRunStepRepository,
)
from app.repositories.work import ApprovalRepository, TaskRepository
from app.schemas.work import ApprovalCreate, TaskCreate
from app.schemas.workforce import (
    WorkforceAgentCreate,
    WorkforceAgentUpdate,
    WorkforceRunStart,
)
from app.services.operations import AuditService
from app.services.permissions import (
    ADMIN_ACCESS,
    APPROVAL_DECIDE,
    CONNECTOR_CREDENTIALS,
    ORGANIZATION_MANAGE,
    ROLE_MANAGE,
    TENANT_PERMISSIONS,
    USER_MANAGE,
)
from app.services.work import ApprovalService, TaskService, WorkItemService
from app.workforce.contracts import (
    TERMINAL_RUN_STATUSES,
    WorkforceRunStatus,
)
from app.workforce.planner import build_plan, understand
from app.workforce.registry import (
    AGENT_BLUEPRINTS,
    ALWAYS_DENIED_TOOLS,
    TOOL_REGISTRY,
    blueprint_for,
    default_agent_blueprints,
    tool_spec,
)
from app.workforce.tools import ToolExecutor

logger = logging.getLogger(__name__)

_AGENT_FORBIDDEN_PERMISSIONS = {
    ADMIN_ACCESS,
    APPROVAL_DECIDE,
    CONNECTOR_CREDENTIALS,
    ORGANIZATION_MANAGE,
    ROLE_MANAGE,
    USER_MANAGE,
}

_DEFAULT_LIMITS = {
    "max_steps": 10,
    "max_tool_calls": 12,
    "max_retries": 2,
    "timeout_seconds": 120,
    "allow_consequential": True,
    "require_verification": True,
}


def _naive_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class WorkforceService:
    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.agents = AgentDefinitionRepository(session)
        self.runs = AgentRunRepository(session)
        self.steps = AgentRunStepRepository(session)
        self.tasks = TaskService(session)
        self.task_repo = TaskRepository(session)
        self.work_items = WorkItemService(session)
        self.approvals = ApprovalService(session)
        self.approval_repo = ApprovalRepository(session)
        self.permissions = PermissionRepository(session)
        self.audit = AuditService(session)
        self.audit_repo = AuditEventRepository(session)

    # --- registry ------------------------------------------------------
    def to_agent_read(
        self,
        agent: AgentDefinition,
        *,
        run_count: int = 0,
        active_runs: int = 0,
        failed_runs: int = 0,
        last_run_at: datetime | None = None,
    ) -> dict[str, Any]:
        return {
            "id": agent.id,
            "key": agent.key,
            "name": agent.name,
            "description": agent.description,
            "agent_type": agent.agent_type,
            "responsibilities": agent.responsibilities or [],
            "provider": agent.provider,
            "model": agent.model,
            "input_schema": agent.input_schema or {},
            "output_schema": agent.output_schema or {},
            "allowed_tools": agent.allowed_tools or [],
            "denied_tools": agent.denied_tools or [],
            "permission_scope": agent.permission_scope or [],
            "execution_limits": agent.execution_limits or {},
            "status": agent.status,
            "enabled": agent.enabled,
            "max_steps": agent.max_steps,
            "is_system": agent.is_system,
            "run_count": run_count,
            "active_runs": active_runs,
            "failed_runs": failed_runs,
            "last_run_at": last_run_at,
            "created_at": agent.created_at,
            "updated_at": agent.updated_at,
        }

    async def list_agents(self, *, organization_id: str) -> list[dict[str, Any]]:
        agents = await self.agents.list(organization_id=organization_id, limit=200)
        runs = await self.runs.list(organization_id=organization_id, limit=1000)
        by_agent: dict[str, list[AgentRun]] = {}
        for run in runs:
            by_agent.setdefault(run.agent_id, []).append(run)
        return [
            self.to_agent_read(
                agent,
                run_count=len(by_agent.get(agent.id, [])),
                active_runs=sum(
                    1
                    for run in by_agent.get(agent.id, [])
                    if run.status
                    in {
                        WorkforceRunStatus.REQUESTED,
                        WorkforceRunStatus.PLANNED,
                        WorkforceRunStatus.AI_WORKING,
                        WorkforceRunStatus.EXECUTING,
                        WorkforceRunStatus.VERIFYING,
                        WorkforceRunStatus.AWAITING_APPROVAL,
                        WorkforceRunStatus.AWAITING_EMPLOYEE,
                    }
                ),
                failed_runs=sum(1 for run in by_agent.get(agent.id, []) if run.status == "failed"),
                last_run_at=max(
                    (run.created_at for run in by_agent.get(agent.id, [])), default=None
                ),
            )
            for agent in agents
        ]

    async def get_agent(self, *, organization_id: str, agent_id: str) -> AgentDefinition:
        agent = await self.agents.get(organization_id=organization_id, entity_id=agent_id)
        if agent is None:
            raise NotFoundError("The agent was not found.")
        return agent

    def _validated_tools(self, tools: list[str]) -> list[str]:
        unknown = [tool for tool in tools if tool not in TOOL_REGISTRY]
        if unknown:
            raise BadRequestError(
                f"Unknown tools: {', '.join(sorted(unknown)[:10])}.",
                details={"unknown_tools": unknown[:20]},
            )
        return [tool for tool in tools if tool not in ALWAYS_DENIED_TOOLS]

    def _validated_permissions(self, permissions: list[str]) -> list[str]:
        unknown = [code for code in permissions if code not in TENANT_PERMISSIONS]
        if unknown:
            raise BadRequestError(
                f"Unknown permissions: {', '.join(sorted(unknown)[:10])}.",
                details={"unknown_permissions": unknown[:20]},
            )
        return [code for code in permissions if code not in _AGENT_FORBIDDEN_PERMISSIONS]

    def _limits(self, values: dict[str, Any] | None) -> dict[str, Any]:
        limits = dict(_DEFAULT_LIMITS)
        limits.update(values or {})
        limits["max_steps"] = min(max(int(limits.get("max_steps", 10)), 1), 30)
        limits["max_tool_calls"] = min(max(int(limits.get("max_tool_calls", 12)), 1), 20)
        limits["max_retries"] = min(max(int(limits.get("max_retries", 2)), 0), 5)
        limits["timeout_seconds"] = min(max(int(limits.get("timeout_seconds", 120)), 5), 900)
        limits["allow_consequential"] = bool(limits.get("allow_consequential", True))
        limits["require_verification"] = True
        return limits

    async def ensure_default_agents(
        self, *, organization_id: str, actor_user_id: str | None
    ) -> list[AgentDefinition]:
        created: list[AgentDefinition] = []
        for blueprint in default_agent_blueprints():
            existing = await self.agents.get_by_key(
                organization_id=organization_id, key=blueprint.key
            )
            if existing is not None:
                continue
            created.append(
                await self.agents.add(
                    AgentDefinition(
                        organization_id=organization_id,
                        key=blueprint.key,
                        name=blueprint.name,
                        description=blueprint.description,
                        agent_type=blueprint.agent_type,
                        responsibilities=list(blueprint.responsibilities),
                        system_prompt=blueprint.system_prompt,
                        input_schema=blueprint.input_schema,
                        output_schema=blueprint.output_schema,
                        allowed_tools=list(blueprint.allowed_tools),
                        denied_tools=sorted(ALWAYS_DENIED_TOOLS),
                        permission_scope=list(blueprint.permission_scope),
                        execution_limits=self._limits(blueprint.execution_limits),
                        status="active",
                        enabled=True,
                        max_steps=int(blueprint.execution_limits.get("max_steps", 10)),
                        is_system=True,
                        created_by_user_id=actor_user_id,
                        metadata_json={"installed_from": "layer_09_defaults"},
                    )
                )
            )
        if created:
            await self.audit.record(
                organization_id=organization_id,
                action="workforce.default_agents_installed",
                entity_type="agent_registry",
                entity_id=None,
                actor_user_id=actor_user_id,
                after={"count": len(created), "keys": [item.key for item in created]},
            )
        return created

    async def create_agent(
        self, *, organization_id: str, payload: WorkforceAgentCreate, actor_user_id: str
    ) -> dict[str, Any]:
        if await self.agents.get_by_key(organization_id=organization_id, key=payload.key):
            raise BadRequestError("An agent with this key already exists.")
        blueprint = blueprint_for(payload.agent_type)
        allowed = payload.allowed_tools or list(blueprint.allowed_tools)
        permissions = payload.permission_scope or list(blueprint.permission_scope)
        responsibilities = payload.responsibilities or list(blueprint.responsibilities)
        limits = self._limits(payload.execution_limits or blueprint.execution_limits)
        if payload.max_steps:
            limits["max_steps"] = min(max(int(payload.max_steps), 1), 30)
        denied = sorted(set(payload.denied_tools) | ALWAYS_DENIED_TOOLS)
        agent = await self.agents.add(
            AgentDefinition(
                organization_id=organization_id,
                key=payload.key,
                name=payload.name,
                description=payload.description,
                agent_type=payload.agent_type,
                responsibilities=responsibilities,
                system_prompt=payload.system_prompt,
                provider=payload.provider,
                model=payload.model,
                input_schema=payload.input_schema or blueprint.input_schema,
                output_schema=payload.output_schema or blueprint.output_schema,
                allowed_tools=[
                    tool for tool in self._validated_tools(allowed) if tool not in denied
                ],
                denied_tools=denied,
                permission_scope=self._validated_permissions(permissions),
                execution_limits=limits,
                status=payload.status,
                enabled=payload.enabled and payload.status == "active",
                max_steps=limits["max_steps"],
                is_system=False,
                created_by_user_id=actor_user_id,
                metadata_json={"installed_from": "tenant_configuration"},
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.agent_created",
            entity_type="agent_definition",
            entity_id=agent.id,
            actor_user_id=actor_user_id,
            after={"key": agent.key, "allowed_tools": agent.allowed_tools},
        )
        return self.to_agent_read(agent)

    async def update_agent(
        self,
        *,
        organization_id: str,
        agent_id: str,
        payload: WorkforceAgentUpdate,
        actor_user_id: str,
    ) -> dict[str, Any]:
        agent = await self.get_agent(organization_id=organization_id, agent_id=agent_id)
        values = payload.model_dump(exclude_unset=True)
        before = {
            "status": agent.status,
            "allowed_tools": agent.allowed_tools,
            "permission_scope": agent.permission_scope,
            "execution_limits": agent.execution_limits,
        }
        if "allowed_tools" in values and values["allowed_tools"] is not None:
            values["allowed_tools"] = [
                tool
                for tool in self._validated_tools(values["allowed_tools"])
                if tool not in set(agent.denied_tools or [])
            ]
        if "denied_tools" in values and values["denied_tools"] is not None:
            values["denied_tools"] = sorted(set(values["denied_tools"]) | ALWAYS_DENIED_TOOLS)
        if "permission_scope" in values and values["permission_scope"] is not None:
            values["permission_scope"] = self._validated_permissions(values["permission_scope"])
        if "execution_limits" in values and values["execution_limits"] is not None:
            values["execution_limits"] = self._limits(values["execution_limits"])
            values["max_steps"] = values["execution_limits"]["max_steps"]
        if values.get("max_steps") is not None:
            merged_limits = self._limits(
                {
                    **(agent.execution_limits or {}),
                    **(values.get("execution_limits") or {}),
                }
            )
            merged_limits["max_steps"] = min(max(int(values["max_steps"]), 1), 30)
            values["execution_limits"] = merged_limits
            values["max_steps"] = merged_limits["max_steps"]
        if "status" in values and values["status"] is not None:
            values["enabled"] = values["status"] == "active"
        if values.get("enabled") is False and "status" not in values:
            values["status"] = "disabled"
        for field, value in values.items():
            setattr(agent, field, value)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.agent_updated",
            entity_type="agent_definition",
            entity_id=agent.id,
            actor_user_id=actor_user_id,
            before=before,
            after={
                "status": agent.status,
                "allowed_tools": agent.allowed_tools,
                "permission_scope": agent.permission_scope,
                "execution_limits": agent.execution_limits,
            },
        )
        await self.session.refresh(agent)
        return self.to_agent_read(agent)

    def tool_catalog(self) -> dict[str, Any]:
        tools = []
        for spec in TOOL_REGISTRY.values():
            tools.append(
                {
                    "name": spec.name,
                    "description": spec.description,
                    "category": spec.category,
                    "required_permission": spec.required_permission,
                    "consequential": spec.consequential,
                    "idempotent": spec.idempotent,
                    "max_attempts": spec.max_attempts,
                    "implemented": hasattr(ToolExecutor, f"_tool_{spec.name}"),
                    "input_schema": spec.input_schema,
                    "output_schema": spec.output_schema,
                }
            )
        return {
            "tools": sorted(tools, key=lambda item: item["name"]),
            "always_denied": sorted(ALWAYS_DENIED_TOOLS),
            "agent_blueprints": [
                {
                    "key": item.key,
                    "name": item.name,
                    "agent_type": item.agent_type,
                    "description": item.description,
                    "responsibilities": list(item.responsibilities),
                    "allowed_tools": list(item.allowed_tools),
                    "permission_scope": list(item.permission_scope),
                    "execution_limits": item.execution_limits,
                }
                for item in AGENT_BLUEPRINTS.values()
            ],
        }

    # --- runs ----------------------------------------------------------
    def to_run_read(self, run: AgentRun, *, agent_name: str | None = None) -> dict[str, Any]:
        return {
            "id": run.id,
            "agent_id": run.agent_id,
            "agent_name": agent_name,
            "status": run.status,
            "input_text": run.input_text,
            "goal": run.goal,
            "output_text": run.output_text,
            "understanding_json": run.understanding_json or {},
            "plan_json": run.plan_json or {},
            "result_json": run.result_json or {},
            "verification_json": run.verification_json or {},
            "risk_level": run.risk_level,
            "idempotency_key": run.idempotency_key,
            "task_id": (run.metadata_json or {}).get("task_id"),
            "escalation_task_id": run.escalation_task_id,
            "error_code": run.error_code,
            "error_message": run.error_message,
            "trace_id": run.trace_id,
            "requested_by_user_id": run.requested_by_user_id,
            "started_at": run.started_at,
            "completed_at": run.completed_at,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
        }

    def to_step_read(self, step: AgentRunStep) -> dict[str, Any]:
        return {
            "id": step.id,
            "step_number": step.step_number,
            "step_key": step.step_key,
            "title": step.title,
            "kind": step.kind,
            "tool": step.tool,
            "status": step.status,
            "depends_on": step.depends_on or [],
            "requires_approval": step.requires_approval,
            "approval_id": step.approval_id,
            "assigned_employee_id": step.assigned_employee_id,
            "risk_level": step.risk_level,
            "idempotency_key": step.idempotency_key,
            "attempt": step.attempt,
            "max_attempts": step.max_attempts,
            "input_json": step.input_json or {},
            "output_json": step.output_json or {},
            "evidence_json": step.evidence_json or [],
            "verification_json": step.verification_json or {},
            "verified": step.verified,
            "error_message": step.error_message,
            "started_at": step.started_at.isoformat() if step.started_at else None,
            "completed_at": step.completed_at.isoformat() if step.completed_at else None,
            "created_at": step.created_at.isoformat() if step.created_at else None,
            "updated_at": step.updated_at.isoformat() if step.updated_at else None,
        }

    async def _ensure_task_ai_working(self, task: Task) -> None:
        if task.status in {
            TaskStatus.COMPLETED,
            TaskStatus.REJECTED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }:
            raise ConflictError("The linked task is already closed.")
        if task.status is TaskStatus.NEW:
            await self.tasks._transition(task, TaskStatus.CLASSIFIED)
        if task.status is TaskStatus.CLASSIFIED:
            await self.tasks._transition(task, TaskStatus.ASSIGNED)
        if task.status is TaskStatus.EMPLOYEE_REQUIRED:
            await self.tasks._transition(task, TaskStatus.ASSIGNED)
        if task.status in {TaskStatus.ASSIGNED, TaskStatus.AI_PARTIALLY_COMPLETED}:
            await self.tasks._transition(task, TaskStatus.AI_WORKING)

    async def _resolve_task(
        self,
        *,
        organization_id: str,
        context: dict[str, Any],
        input_text: str,
        actor_user_id: str,
    ) -> Task:
        task_id = context.get("task_id")
        task: Task | None = None
        if task_id:
            task = await self.tasks.get_or_404(
                organization_id=organization_id, task_id=str(task_id)
            )
        if context.get("work_item_id"):
            work_item = await self.work_items.get_or_404(
                organization_id=organization_id,
                work_item_id=str(context["work_item_id"]),
            )
            if work_item.task_id:
                if task is not None and task.id != work_item.task_id:
                    raise BadRequestError("The work item and task references do not match.")
                task = await self.tasks.get_or_404(
                    organization_id=organization_id, task_id=work_item.task_id
                )
            elif task is not None:
                work_item.task_id = task.id
                await self.session.flush()
        if task is None:
            try:
                priority = WorkItemPriority(str(context.get("priority") or "normal"))
            except ValueError as exc:
                raise BadRequestError("The requested priority is not valid.") from exc
            task = await self.tasks.create(
                organization_id=organization_id,
                payload=TaskCreate(
                    title=input_text.strip().splitlines()[0][:255] or "AI workforce task",
                    description=input_text[:10000],
                    priority=priority,
                    category="ai_workforce",
                    assigned_employee_id=context.get("assigned_employee_id"),
                    ai_required=True,
                    metadata_json={"created_by_workforce": True},
                ),
                created_by_user_id=actor_user_id,
            )
            if context.get("work_item_id"):
                work_item = await self.work_items.get_or_404(
                    organization_id=organization_id,
                    work_item_id=str(context["work_item_id"]),
                )
                work_item.task_id = task.id
                await self.session.flush()
        await self._ensure_task_ai_working(task)
        return task

    async def start_run(
        self,
        *,
        organization_id: str,
        payload: WorkforceRunStart,
        actor_user_id: str,
        permissions: set[str] | frozenset[str],
    ) -> AgentRun:
        if payload.idempotency_key:
            existing = await self.runs.get_by_idempotency(
                organization_id=organization_id,
                idempotency_key=payload.idempotency_key,
            )
            if existing is not None:
                return existing
        agent = await self.get_agent(organization_id=organization_id, agent_id=payload.agent_id)
        if not agent.enabled or agent.status != "active":
            raise BadRequestError("The agent is not active.")
        context = dict(payload.context or {})
        if payload.task_id:
            context["task_id"] = payload.task_id
        if payload.work_item_id:
            context["work_item_id"] = payload.work_item_id
        task = await self._resolve_task(
            organization_id=organization_id,
            context=context,
            input_text=payload.input_text,
            actor_user_id=actor_user_id,
        )
        context["task_id"] = task.id
        understanding = understand(agent=agent, input_text=payload.input_text, context=context)
        if understanding.deadline_at is not None and task.due_at is None:
            task.due_at = understanding.deadline_at
            await self.session.flush()
        limits = agent.execution_limits or {}
        plan = build_plan(
            agent=agent,
            understanding=understanding,
            context=context,
            max_steps=int(limits.get("max_steps", agent.max_steps or 10)),
            max_tool_calls=int(limits.get("max_tool_calls", 12)),
        )
        run = await self.runs.add(
            AgentRun(
                organization_id=organization_id,
                agent_id=agent.id,
                status=WorkforceRunStatus.REQUESTED.value,
                input_text=payload.input_text,
                goal=understanding.goal,
                understanding_json=understanding.model_dump(mode="json"),
                plan_json=plan.model_dump(mode="json"),
                authorized_permissions=sorted(set(permissions)),
                risk_level=understanding.risk_level,
                idempotency_key=payload.idempotency_key,
                trace_id=uuid.uuid4().hex,
                requested_by_user_id=actor_user_id,
                started_at=_naive_now(),
                metadata_json={
                    "task_id": task.id,
                    "agent_key": agent.key,
                    "context": context,
                },
            )
        )
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.requested",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.AGENT,
            after={
                "agent_id": agent.id,
                "goal": understanding.goal,
                "risk_level": understanding.risk_level,
                "idempotency_key": payload.idempotency_key,
            },
        )
        for index, step in enumerate(plan.steps, start=1):
            spec = tool_spec(step.tool) if step.tool else None
            await self.steps.add(
                AgentRunStep(
                    organization_id=organization_id,
                    run_id=run.id,
                    step_number=index,
                    step_key=step.step_key,
                    title=step.title,
                    kind=step.kind,
                    tool=step.tool or "employee",
                    status="planned",
                    depends_on=step.depends_on,
                    requires_approval=step.requires_approval,
                    assigned_employee_id=step.assigned_employee_id,
                    risk_level=step.risk_level,
                    idempotency_key=f"{run.id}:{step.step_key}",
                    max_attempts=spec.max_attempts if spec else 1,
                    input_json=step.arguments,
                )
            )
        run.status = WorkforceRunStatus.PLANNED.value
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.planned",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.AGENT,
            after=plan.model_dump(mode="json"),
        )
        await self._execute_run(
            organization_id=organization_id,
            run=run,
            agent=agent,
            actor_user_id=actor_user_id,
            permissions=set(permissions),
            initial_status=WorkforceRunStatus.AI_WORKING,
        )
        await self.session.refresh(run)
        return run

    async def _execute_run(
        self,
        *,
        organization_id: str,
        run: AgentRun,
        agent: AgentDefinition,
        actor_user_id: str,
        permissions: set[str],
        initial_status: WorkforceRunStatus,
    ) -> None:
        if run.status in {item.value for item in TERMINAL_RUN_STATUSES}:
            return
        run.status = initial_status.value
        run.started_at = run.started_at or _naive_now()
        await self.session.flush()
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        completed = {step.step_key for step in steps if step.status in {"succeeded", "completed"}}
        prior_outputs = {
            step.step_key: step.output_json
            for step in steps
            if step.step_key and step.status in {"succeeded", "completed"}
        }
        executor = ToolExecutor(
            self.session,
            settings=self.settings,
            organization_id=organization_id,
            user_id=actor_user_id,
            permissions=permissions,
            agent=agent,
            run=run,
        )
        executor.prior_outputs = prior_outputs
        executor.prior_evidence = self._collect_evidence(steps)
        context = (run.metadata_json or {}).get("context") or {}
        max_tool_calls = int((agent.execution_limits or {}).get("max_tool_calls", 12))
        tool_calls = sum(int(item.attempt or 0) for item in steps if item.kind == "tool")

        for step in steps:
            if step.step_key in completed:
                continue
            if step.status in {"awaiting_approval", "awaiting_employee"}:
                run.status = (
                    WorkforceRunStatus.AWAITING_APPROVAL.value
                    if step.status == "awaiting_approval"
                    else WorkforceRunStatus.AWAITING_EMPLOYEE.value
                )
                await self.session.flush()
                return
            if not set(step.depends_on or []).issubset(completed):
                continue
            if step.kind == "employee":
                step.status = "awaiting_employee"
                step.started_at = step.started_at or _naive_now()
                step.assigned_employee_id = step.assigned_employee_id or context.get(
                    "assigned_employee_id"
                )
                run.status = WorkforceRunStatus.AWAITING_EMPLOYEE.value
                run.escalation_task_id = (run.metadata_json or {}).get("task_id")
                await self.session.flush()
                await self.audit.record(
                    organization_id=organization_id,
                    action="workforce.run.awaiting_employee",
                    entity_type="agent_run",
                    entity_id=run.id,
                    actor_user_id=actor_user_id,
                    actor_type=ActorType.AGENT,
                    after={"step_key": step.step_key, "title": step.title},
                )
                await self._transition_task_for_run(
                    organization_id=organization_id,
                    run=run,
                    target=TaskStatus.EMPLOYEE_REQUIRED,
                )
                return
            spec = tool_spec(step.tool)
            if step.status != "approved" and (
                step.requires_approval or (spec and spec.consequential)
            ):
                try:
                    executor.authorize(step.tool)
                except Exception as exc:  # noqa: BLE001 - authorization failure is recorded
                    step.status = "failed"
                    step.error_message = str(exc)[:2000]
                    step.completed_at = _naive_now()
                    run.status = (
                        WorkforceRunStatus.PARTIALLY_COMPLETED.value
                        if completed
                        else WorkforceRunStatus.FAILED.value
                    )
                    run.error_code = "tool_not_authorized"
                    run.error_message = str(exc)[:2000]
                    await self.session.flush()
                    await self._create_escalation_task(
                        organization_id=organization_id,
                        run=run,
                        reason=run.error_message,
                        context=context,
                    )
                    await self.audit.record(
                        organization_id=organization_id,
                        action="workforce.tool.denied",
                        entity_type="agent_run",
                        entity_id=run.id,
                        actor_user_id=actor_user_id,
                        actor_type=ActorType.AGENT,
                        after={"step_key": step.step_key, "tool": step.tool},
                        result="failure",
                    )
                    await self._transition_task_for_run(
                        organization_id=organization_id,
                        run=run,
                        target=TaskStatus.FAILED,
                    )
                    return
                approval = await self._request_step_approval(
                    organization_id=organization_id,
                    run=run,
                    agent=agent,
                    step=step,
                    actor_user_id=actor_user_id,
                    steps=steps,
                )
                step.status = "awaiting_approval"
                step.requires_approval = True
                step.approval_id = approval.id
                run.status = WorkforceRunStatus.AWAITING_APPROVAL.value
                await self.session.flush()
                await self.audit.record(
                    organization_id=organization_id,
                    action="workforce.run.awaiting_approval",
                    entity_type="agent_run",
                    entity_id=run.id,
                    actor_user_id=actor_user_id,
                    actor_type=ActorType.AGENT,
                    after={"step_key": step.step_key, "approval_id": approval.id},
                )
                return

            step.status = "running"
            step.started_at = step.started_at or _naive_now()
            await self.session.flush()
            await self.audit.record(
                organization_id=organization_id,
                action="workforce.step.started",
                entity_type="agent_run",
                entity_id=run.id,
                actor_user_id=actor_user_id,
                actor_type=ActorType.AGENT,
                after={"step_key": step.step_key, "tool": step.tool},
            )
            outcome = None
            last_error: Exception | None = None
            attempts = max(1, step.max_attempts or 1)
            for attempt in range(1, attempts + 1):
                if tool_calls >= max_tool_calls:
                    last_error = ConflictError("The agent tool-call limit was reached.")
                    break
                tool_calls += 1
                step.attempt = attempt
                await self.session.flush()
                try:
                    await self.audit.record(
                        organization_id=organization_id,
                        action="workforce.tool.call",
                        entity_type="agent_run",
                        entity_id=run.id,
                        actor_user_id=actor_user_id,
                        actor_type=ActorType.AGENT,
                        after={
                            "step_key": step.step_key,
                            "tool": step.tool,
                            "attempt": attempt,
                            "arguments": step.input_json,
                        },
                    )
                    outcome = await executor.execute(
                        step.tool,
                        step.input_json or {},
                        step_key=step.step_key or step.id,
                        idempotency_key=step.idempotency_key,
                    )
                    step.verification_json = outcome.verification
                    if outcome.verification.get("status") != "verified":
                        raise ConflictError("The tool result could not be verified.")
                    step.status = "succeeded"
                    step.output_json = outcome.output
                    step.evidence_json = outcome.evidence
                    step.verification_json = outcome.verification
                    step.verified = True
                    step.error_message = None
                    step.completed_at = _naive_now()
                    completed.add(step.step_key or step.id)
                    prior_outputs[step.step_key or step.id] = outcome.output
                    executor.prior_outputs = prior_outputs
                    executor.prior_evidence.extend(outcome.evidence)
                    await self.session.flush()
                    await self.audit.record(
                        organization_id=organization_id,
                        action="workforce.tool.succeeded",
                        entity_type="agent_run",
                        entity_id=run.id,
                        actor_user_id=actor_user_id,
                        actor_type=ActorType.AGENT,
                        after={
                            "step_key": step.step_key,
                            "tool": step.tool,
                            "attempt": attempt,
                            "external_ref": outcome.external_ref,
                        },
                    )
                    await self.audit.record(
                        organization_id=organization_id,
                        action="workforce.step.verified",
                        entity_type="agent_run",
                        entity_id=run.id,
                        actor_user_id=actor_user_id,
                        actor_type=ActorType.AGENT,
                        after={
                            "step_key": step.step_key,
                            "method": outcome.verification.get("method"),
                        },
                    )
                    last_error = None
                    break
                except Exception as exc:  # noqa: BLE001 - failure is recorded and escalated
                    last_error = exc
                    step.error_message = str(exc)[:2000]
                    await self.session.flush()
                    await self.audit.record(
                        organization_id=organization_id,
                        action="workforce.tool.failed",
                        entity_type="agent_run",
                        entity_id=run.id,
                        actor_user_id=actor_user_id,
                        actor_type=ActorType.AGENT,
                        after={
                            "step_key": step.step_key,
                            "tool": step.tool,
                            "attempt": attempt,
                            "error": str(exc)[:500],
                        },
                        result="failure",
                    )
                    if attempt < attempts and (spec.idempotent if spec else True):
                        continue
                    break
            if last_error is not None or outcome is None:
                step.status = "failed"
                step.completed_at = _naive_now()
                run.status = (
                    WorkforceRunStatus.PARTIALLY_COMPLETED.value
                    if completed
                    else WorkforceRunStatus.FAILED.value
                )
                run.error_code = type(last_error).__name__ if last_error else "tool_failed"
                run.error_message = str(last_error)[:2000] if last_error else "Tool failed."
                await self.session.flush()
                await self._create_escalation_task(
                    organization_id=organization_id,
                    run=run,
                    reason=run.error_message or "AI workforce step failed.",
                    context=context,
                )
                await self.audit.record(
                    organization_id=organization_id,
                    action="workforce.run.failed",
                    entity_type="agent_run",
                    entity_id=run.id,
                    actor_user_id=actor_user_id,
                    actor_type=ActorType.AGENT,
                    after={
                        "step_key": step.step_key,
                        "status": run.status,
                        "error": run.error_message,
                    },
                    result="failure",
                )
                await self._transition_task_for_run(
                    organization_id=organization_id,
                    run=run,
                    target=TaskStatus.FAILED,
                )
                return

        run.status = WorkforceRunStatus.VERIFYING.value
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.verifying",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.AGENT,
        )
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        tool_steps = [step for step in steps if step.kind == "tool"]
        all_verified = bool(tool_steps) and all(step.verified for step in tool_steps)
        run.verification_json = {
            "status": "verified" if all_verified else "partial",
            "verified_at": _naive_now().isoformat(),
            "steps": [
                {
                    "step_key": step.step_key,
                    "tool": step.tool,
                    "status": step.status,
                    "verified": step.verified,
                    "method": (step.verification_json or {}).get("method"),
                }
                for step in steps
            ],
        }
        run.result_json = {
            "summary": self._summary(agent, run, steps),
            "evidence": self._collect_evidence(steps),
            "steps": [self.to_step_read(step) for step in steps],
        }
        run.output_text = run.result_json["summary"]
        run.status = (
            WorkforceRunStatus.COMPLETED.value
            if all_verified
            else WorkforceRunStatus.PARTIALLY_COMPLETED.value
        )
        run.completed_at = _naive_now()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action=(
                "workforce.run.completed" if all_verified else "workforce.run.partially_completed"
            ),
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.AGENT,
            after={"verification": run.verification_json, "result": run.result_json["summary"]},
        )
        await self._transition_task_for_run(
            organization_id=organization_id,
            run=run,
            target=TaskStatus.AI_COMPLETED if all_verified else TaskStatus.AI_PARTIALLY_COMPLETED,
        )
        if all_verified:
            await self._transition_task_for_run(
                organization_id=organization_id,
                run=run,
                target=TaskStatus.COMPLETED,
            )

    async def _request_step_approval(
        self,
        *,
        organization_id: str,
        run: AgentRun,
        agent: AgentDefinition,
        step: AgentRunStep,
        actor_user_id: str,
        steps: list[AgentRunStep],
    ) -> Any:
        task_id = (run.metadata_json or {}).get("task_id")
        if not task_id:
            raise ConflictError("The run has no linked task for approval.")
        approval = await self.approvals.create(
            organization_id=organization_id,
            task_id=str(task_id),
            payload=ApprovalCreate(
                proposed_action=step.tool,
                target_type="agent_action",
                target_id=agent.id,
                change_summary=step.title or f"Run {step.tool}",
                payload={
                    "workforce_run_id": run.id,
                    "step_id": step.id,
                    "step_key": step.step_key,
                    "agent_id": agent.id,
                    "tool": step.tool,
                    "arguments": step.input_json or {},
                },
                evidence_json=self._collect_evidence(steps),
                expires_at=_naive_now() + timedelta(days=7),
            ),
            requested_by_user_id=actor_user_id,
        )
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.approval.requested",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            actor_type=ActorType.AGENT,
            after={
                "step_key": step.step_key,
                "approval_id": approval.id,
                "tool": step.tool,
                "parameters_hash": approval.parameters_hash,
            },
        )
        return approval

    async def _transition_task_for_run(
        self, *, organization_id: str, run: AgentRun, target: TaskStatus
    ) -> None:
        task_id = (run.metadata_json or {}).get("task_id")
        if not task_id:
            return
        task = await self.tasks.get_or_404(organization_id=organization_id, task_id=str(task_id))
        if task.status is target:
            return
        try:
            if target is TaskStatus.COMPLETED and task.status is TaskStatus.AI_COMPLETED:
                await self.tasks._transition(task, TaskStatus.COMPLETED)
            elif target is TaskStatus.AI_COMPLETED and task.status is TaskStatus.AI_WORKING:
                await self.tasks._transition(task, TaskStatus.AI_COMPLETED)
            elif (
                target is TaskStatus.AI_PARTIALLY_COMPLETED and task.status is TaskStatus.AI_WORKING
            ):
                await self.tasks._transition(task, TaskStatus.AI_PARTIALLY_COMPLETED)
            elif target is TaskStatus.EMPLOYEE_REQUIRED and task.status in {
                TaskStatus.AI_WORKING,
                TaskStatus.AI_PARTIALLY_COMPLETED,
            }:
                if task.status is TaskStatus.AI_WORKING:
                    await self.tasks._transition(task, TaskStatus.AI_PARTIALLY_COMPLETED)
                await self.tasks._transition(task, TaskStatus.EMPLOYEE_REQUIRED)
            elif target is TaskStatus.FAILED and task.status in {
                TaskStatus.AI_WORKING,
                TaskStatus.AI_PARTIALLY_COMPLETED,
            }:
                if task.status is TaskStatus.AI_WORKING:
                    await self.tasks._transition(task, TaskStatus.AI_PARTIALLY_COMPLETED)
                await self.tasks._transition(task, TaskStatus.FAILED)
            else:
                await self.tasks._transition(task, target)
        except Exception as exc:  # noqa: BLE001 - task state is secondary to the run audit
            logger.warning(
                "workforce_task_transition_failed",
                extra={
                    "event": "workforce_task_transition_failed",
                    "run_id": run.id,
                    "task_id": task.id,
                    "target": target.value,
                    "error": str(exc),
                },
            )

    async def _create_escalation_task(
        self,
        *,
        organization_id: str,
        run: AgentRun,
        reason: str,
        context: dict[str, Any],
    ) -> Task:
        task = await self.tasks.create(
            organization_id=organization_id,
            payload=TaskCreate(
                title=f"AI workforce escalation: {run.goal or run.input_text[:120]}"[:255],
                description=reason[:5000],
                priority=WorkItemPriority.HIGH,
                category="ai_workforce_escalation",
                assigned_employee_id=context.get("assigned_employee_id"),
                metadata_json={"workforce_run_id": run.id, "escalation": True},
            ),
            created_by_user_id=run.requested_by_user_id or "",
        )
        run.escalation_task_id = task.id
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.escalation.created",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=run.requested_by_user_id,
            actor_type=ActorType.AGENT,
            after={"task_id": task.id, "reason": reason[:500]},
        )
        return task

    @staticmethod
    def _collect_evidence(steps: list[AgentRunStep]) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        for step in steps:
            for item in step.evidence_json or []:
                if isinstance(item, dict):
                    evidence.append({**item, "step_key": step.step_key})
        deduped: dict[tuple[str, str], dict[str, Any]] = {}
        for item in evidence:
            deduped[(str(item.get("type")), str(item.get("id")))] = item
        return list(deduped.values())[:30]

    @staticmethod
    def _summary(agent: AgentDefinition, run: AgentRun, steps: list[AgentRunStep]) -> str:
        succeeded = sum(1 for step in steps if step.status == "succeeded")
        verified = sum(1 for step in steps if step.verified)
        return (
            f"{agent.name} completed {succeeded} of {len(steps)} planned steps for "
            f"'{run.goal or run.input_text[:120]}'. {verified} step results were verified "
            "against authoritative records. Consequential actions require approval."
        )

    # --- read/control --------------------------------------------------
    async def list_runs(
        self,
        *,
        organization_id: str,
        status: str | None = None,
        agent_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        runs = await self.runs.list_filtered(
            organization_id=organization_id,
            status=status,
            agent_id=agent_id,
            limit=limit,
            offset=offset,
        )
        agents = {
            agent.id: agent.name
            for agent in await self.agents.list(organization_id=organization_id, limit=200)
        }
        return [self.to_run_read(run, agent_name=agents.get(run.agent_id)) for run in runs]

    async def get_run(self, *, organization_id: str, run_id: str) -> AgentRun:
        run = await self.runs.get(organization_id=organization_id, entity_id=run_id)
        if run is None:
            raise NotFoundError("The workforce run was not found.")
        return run

    async def get_run_detail(self, *, organization_id: str, run_id: str) -> dict[str, Any]:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        agent = await self.get_agent(organization_id=organization_id, agent_id=run.agent_id)
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        approvals = await self.approval_repo.list_filtered(
            organization_id=organization_id, limit=200
        )
        run_approvals = [
            approval
            for approval in approvals
            if (approval.payload or {}).get("workforce_run_id") == run.id
        ]
        audit_events = await self.audit_repo.list_filtered(
            organization_id=organization_id,
            entity_type="agent_run",
            entity_id=run.id,
            limit=200,
        )
        return {
            **self.to_run_read(run, agent_name=agent.name),
            "agent": self.to_agent_read(agent),
            "steps": [self.to_step_read(step) for step in steps],
            "approvals": run_approvals,
            "audit_events": [
                {
                    "id": event.id,
                    "action": event.action,
                    "actor_user_id": event.actor_user_id,
                    "actor_type": event.actor_type.value,
                    "before": event.before,
                    "after": event.after,
                    "result": event.result,
                    "occurred_at": event.occurred_at.isoformat() if event.occurred_at else None,
                }
                for event in audit_events
            ],
        }

    async def overview(self, *, organization_id: str) -> dict[str, Any]:
        runs = await self.runs.list(organization_id=organization_id, limit=1000)
        agents = await self.list_agents(organization_id=organization_id)
        pending = await self.approval_repo.list_filtered(
            organization_id=organization_id,
            status=ApprovalStatus.PENDING,
            target_type="agent_action",
            limit=100,
        )
        recent = runs[:10]
        return {
            "active_agents": sum(1 for agent in agents if agent["enabled"]),
            "assigned_work": sum(1 for run in runs if run.metadata_json.get("task_id")),
            "running_executions": sum(
                1
                for run in runs
                if run.status
                in {
                    WorkforceRunStatus.AI_WORKING.value,
                    WorkforceRunStatus.EXECUTING.value,
                    WorkforceRunStatus.VERIFYING.value,
                }
            ),
            "completed_work": sum(
                1 for run in runs if run.status == WorkforceRunStatus.COMPLETED.value
            ),
            "failed_work": sum(1 for run in runs if run.status == WorkforceRunStatus.FAILED.value),
            "awaiting_approval": sum(
                1 for run in runs if run.status == WorkforceRunStatus.AWAITING_APPROVAL.value
            ),
            "awaiting_employee": sum(
                1 for run in runs if run.status == WorkforceRunStatus.AWAITING_EMPLOYEE.value
            ),
            "recent_runs": [
                self.to_run_read(
                    run,
                    agent_name=next(
                        (agent["name"] for agent in agents if agent["id"] == run.agent_id),
                        None,
                    ),
                )
                for run in recent
            ],
            "pending_approvals": pending,
            "agents": agents,
        }

    async def cancel_run(
        self, *, organization_id: str, run_id: str, actor_user_id: str
    ) -> AgentRun:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        if run.status in {item.value for item in TERMINAL_RUN_STATUSES}:
            raise ConflictError("The workforce run is already closed.")
        run.status = WorkforceRunStatus.CANCELLED.value
        run.completed_at = _naive_now()
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        for step in steps:
            if step.status in {"planned", "running", "awaiting_approval", "awaiting_employee"}:
                step.status = "cancelled"
                step.completed_at = _naive_now()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.cancelled",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
        )
        await self._transition_task_for_run(
            organization_id=organization_id, run=run, target=TaskStatus.CANCELLED
        )
        await self.session.refresh(run)
        return run

    async def resume_after_approval(
        self,
        *,
        organization_id: str,
        run_id: str,
        approval_id: str,
        actor_user_id: str,
    ) -> AgentRun:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        if run.status in {item.value for item in TERMINAL_RUN_STATUSES}:
            raise ConflictError("The workforce run is already closed.")
        approval = await self.approvals.get_or_404(
            organization_id=organization_id, approval_id=approval_id
        )
        if approval.status.value != "approved":
            raise ConflictError("The workforce action has not been approved.")
        if (approval.payload or {}).get("workforce_run_id") != run.id:
            raise BadRequestError("The approval does not belong to this workforce run.")
        step_id = (approval.payload or {}).get("step_id")
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        step = next((item for item in steps if item.id == step_id), None)
        if step is None:
            raise NotFoundError("The approved workforce step was not found.")
        tool = (approval.payload or {}).get("tool")
        arguments = (approval.payload or {}).get("arguments") or {}
        if not isinstance(tool, str) or not isinstance(arguments, dict):
            raise ConflictError("The approved action has no executable tool or parameters.")
        if tool != approval.proposed_action:
            raise ConflictError("The approved action name does not match the executable tool.")
        self.approvals.verify_parameters(approval, approval.proposed_action, approval.payload or {})
        step.tool = tool
        step.input_json = arguments
        step.requires_approval = True
        step.status = "approved"
        run.status = WorkforceRunStatus.APPROVED.value
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.approved",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            after={"approval_id": approval.id, "step_key": step.step_key},
        )
        current = set(
            await self.permissions.codes_for_user(
                organization_id=organization_id, user_id=run.requested_by_user_id or actor_user_id
            )
        )
        authorized = set(run.authorized_permissions or [])
        permissions = current & authorized if authorized else current
        run.status = WorkforceRunStatus.EXECUTING.value
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.resumed",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            after={"approval_id": approval.id, "step_key": step.step_key},
        )
        await self._execute_run(
            organization_id=organization_id,
            run=run,
            agent=await self.get_agent(organization_id=organization_id, agent_id=run.agent_id),
            actor_user_id=run.requested_by_user_id or actor_user_id,
            permissions=set(permissions),
            initial_status=WorkforceRunStatus.EXECUTING,
        )
        await self.session.refresh(run)
        return run

    async def mark_rejected(
        self,
        *,
        organization_id: str,
        run_id: str,
        approval_id: str,
        actor_user_id: str,
    ) -> AgentRun:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        if run.status in {item.value for item in TERMINAL_RUN_STATUSES}:
            return run
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        step = next((item for item in steps if item.approval_id == approval_id), None)
        if step is not None:
            step.status = "rejected"
            step.completed_at = _naive_now()
        run.status = WorkforceRunStatus.REJECTED.value
        run.completed_at = _naive_now()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.rejected",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            after={"approval_id": approval_id, "step_key": step.step_key if step else None},
        )
        await self.session.refresh(run)
        return run

    async def mark_approval_expired(
        self,
        *,
        organization_id: str,
        run_id: str,
        approval_id: str,
    ) -> AgentRun:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        if run.status in {item.value for item in TERMINAL_RUN_STATUSES}:
            return run
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        step = next((item for item in steps if item.approval_id == approval_id), None)
        if step is not None:
            step.status = "expired"
            step.completed_at = _naive_now()
        run.status = WorkforceRunStatus.FAILED.value
        run.error_code = "approval_expired"
        run.error_message = "The required approval expired before a decision was recorded."
        run.completed_at = _naive_now()
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.approval.expired",
            entity_type="agent_run",
            entity_id=run.id,
            actor_type=ActorType.SYSTEM,
            after={"approval_id": approval_id, "step_key": step.step_key if step else None},
            result="failure",
        )
        await self._transition_task_for_run(
            organization_id=organization_id, run=run, target=TaskStatus.CANCELLED
        )
        await self.session.refresh(run)
        return run

    async def resume_employee(
        self,
        *,
        organization_id: str,
        run_id: str,
        actor_user_id: str,
        note: str | None = None,
    ) -> AgentRun:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        if run.status != WorkforceRunStatus.AWAITING_EMPLOYEE.value:
            raise ConflictError("The workforce run is not waiting for an employee.")
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        pending = next((item for item in steps if item.status == "awaiting_employee"), None)
        if pending is None:
            raise ConflictError("No employee step is pending.")
        pending.status = "succeeded"
        pending.output_json = {"employee_completed": True, "note": note}
        pending.verification_json = {
            "status": "verified",
            "method": "employee_confirmation",
            "checked_at": _naive_now().isoformat(),
            "details": note or "Employee confirmed completion.",
        }
        pending.verified = True
        pending.completed_at = _naive_now()
        run.status = WorkforceRunStatus.EXECUTING.value
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.employee_resumed",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
            after={"step_key": pending.step_key, "note": note},
        )
        current = set(
            await self.permissions.codes_for_user(
                organization_id=organization_id, user_id=run.requested_by_user_id or actor_user_id
            )
        )
        authorized = set(run.authorized_permissions or [])
        permissions = current & authorized if authorized else current
        await self._execute_run(
            organization_id=organization_id,
            run=run,
            agent=await self.get_agent(organization_id=organization_id, agent_id=run.agent_id),
            actor_user_id=run.requested_by_user_id or actor_user_id,
            permissions=set(permissions),
            initial_status=WorkforceRunStatus.EXECUTING,
        )
        await self.session.refresh(run)
        return run

    async def retry_run(self, *, organization_id: str, run_id: str, actor_user_id: str) -> AgentRun:
        run = await self.get_run(organization_id=organization_id, run_id=run_id)
        if run.status not in {
            WorkforceRunStatus.FAILED.value,
            WorkforceRunStatus.PARTIALLY_COMPLETED.value,
        }:
            raise ConflictError("Only a failed or partially completed run can be retried.")
        if run.error_code == "approval_expired":
            raise ConflictError("An expired approval run cannot be retried; start a new run.")
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        for step in steps:
            if step.status == "failed":
                step.status = "planned"
                step.error_message = None
                step.attempt = 0
                step.verified = False
        run.status = WorkforceRunStatus.EXECUTING.value
        run.error_code = None
        run.error_message = None
        task_id = (run.metadata_json or {}).get("task_id")
        if task_id:
            task = await self.tasks.get_or_404(
                organization_id=organization_id, task_id=str(task_id)
            )
            if task.status is TaskStatus.FAILED:
                await self.tasks.reopen(task)
                await self.audit.record(
                    organization_id=organization_id,
                    action="workforce.run.task_reopened",
                    entity_type="task",
                    entity_id=task.id,
                    actor_user_id=actor_user_id,
                )
            await self._ensure_task_ai_working(task)
        await self.session.flush()
        await self.audit.record(
            organization_id=organization_id,
            action="workforce.run.retried",
            entity_type="agent_run",
            entity_id=run.id,
            actor_user_id=actor_user_id,
        )
        current = set(
            await self.permissions.codes_for_user(
                organization_id=organization_id, user_id=run.requested_by_user_id or actor_user_id
            )
        )
        authorized = set(run.authorized_permissions or [])
        permissions = current & authorized if authorized else current
        await self._execute_run(
            organization_id=organization_id,
            run=run,
            agent=await self.get_agent(organization_id=organization_id, agent_id=run.agent_id),
            actor_user_id=run.requested_by_user_id or actor_user_id,
            permissions=set(permissions),
            initial_status=WorkforceRunStatus.EXECUTING,
        )
        await self.session.refresh(run)
        return run
