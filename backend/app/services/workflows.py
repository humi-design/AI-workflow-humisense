"""Workflow definitions and execution using the agent, task and approval services."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.models.enums import ApprovalStatus
from app.models.platform import (
    WorkflowDefinition as WorkflowDefinitionModel,
)
from app.models.platform import (
    WorkflowRun,
    WorkflowStepRun,
)
from app.repositories.platform import (
    WorkflowDefinitionRepository,
    WorkflowRunRepository,
    WorkflowStepRunRepository,
)
from app.schemas.ai_platform import AgentRunRequest, WorkflowCreate
from app.schemas.work import ApprovalCreate
from app.services.agents import AgentService
from app.services.work import ApprovalService

logger = logging.getLogger(__name__)


class WorkflowService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.definitions = WorkflowDefinitionRepository(session)
        self.runs = WorkflowRunRepository(session)
        self.steps = WorkflowStepRunRepository(session)
        self.agents = AgentService(session, settings=settings)

    def to_read(self, definition: WorkflowDefinitionModel) -> dict[str, Any]:
        return {
            "id": definition.id,
            "key": definition.key,
            "name": definition.name,
            "version": definition.version,
            "definition": definition.definition_json,
            "enabled": definition.enabled,
            "created_at": definition.created_at,
        }

    async def list(self, *, organization_id: str) -> list[dict[str, Any]]:
        return [
            self.to_read(item)
            for item in await self.definitions.list(organization_id=organization_id, limit=100)
        ]

    async def create(
        self, *, organization_id: str, payload: WorkflowCreate, actor_user_id: str
    ) -> dict[str, Any]:
        steps = payload.definition.get("steps")
        if not isinstance(steps, list) or not steps:
            raise BadRequestError("A workflow requires a non-empty steps array.")
        definition = await self.definitions.add(
            WorkflowDefinitionModel(
                organization_id=organization_id,
                key=payload.key,
                name=payload.name,
                version=payload.version,
                definition_json=payload.definition,
                enabled=payload.enabled,
                created_by_user_id=actor_user_id,
            )
        )
        return self.to_read(definition)

    async def _definition(
        self, *, organization_id: str, workflow_id: str
    ) -> WorkflowDefinitionModel:
        definition = await self.definitions.get(
            organization_id=organization_id, entity_id=workflow_id
        )
        if definition is None:
            raise NotFoundError("The workflow was not found.")
        return definition

    async def start(
        self,
        *,
        organization_id: str,
        workflow_id: str,
        payload: dict[str, Any],
        actor_user_id: str,
    ) -> WorkflowRun:
        definition = await self._definition(
            organization_id=organization_id, workflow_id=workflow_id
        )
        if not definition.enabled:
            raise BadRequestError("The workflow is disabled.")
        run = await self.runs.add(
            WorkflowRun(
                organization_id=organization_id,
                workflow_id=definition.id,
                status="running",
                input_json=payload,
                trace_id=uuid.uuid4().hex,
                requested_by_user_id=actor_user_id,
                started_at=datetime.now(UTC).replace(tzinfo=None),
            )
        )
        await self._execute(
            organization_id=organization_id,
            definition=definition,
            run=run,
            actor_user_id=actor_user_id,
        )
        return run

    async def _execute(
        self,
        *,
        organization_id: str,
        definition: WorkflowDefinitionModel,
        run: WorkflowRun,
        actor_user_id: str,
    ) -> None:
        steps = definition.definition_json.get("steps") or []
        completed = {
            step.step_key
            for step in await self.steps.list_for_run(
                organization_id=organization_id, run_id=run.id
            )
            if step.status == "succeeded"
        }
        outputs = {
            step.step_key: step.output_json
            for step in await self.steps.list_for_run(
                organization_id=organization_id, run_id=run.id
            )
            if step.status == "succeeded"
        }
        try:
            for step in steps:
                key = str(step.get("key") or "")
                if not key or key in completed:
                    continue
                dependencies = set(step.get("depends_on") or [])
                if not dependencies.issubset(completed):
                    continue
                existing = next(
                    (
                        item
                        for item in await self.steps.list_for_run(
                            organization_id=organization_id, run_id=run.id
                        )
                        if item.step_key == key
                    ),
                    None,
                )
                step_run = existing or await self.steps.add(
                    WorkflowStepRun(
                        organization_id=organization_id,
                        run_id=run.id,
                        step_key=key,
                        status="running",
                        started_at=datetime.now(UTC).replace(tzinfo=None),
                    )
                )
                kind = str(step.get("kind") or "")
                config = step.get("config") or {}
                try:
                    if kind == "agent":
                        agent_id = str(config.get("agent_id") or "")
                        input_text = str(config.get("input") or run.input_json.get("input") or "")
                        agent_run = await self.agents.run(
                            organization_id=organization_id,
                            agent_id=agent_id,
                            payload=AgentRunRequest(
                                input_text=input_text,
                                tool_calls=config.get("tool_calls") or [],
                            ),
                            actor_user_id=actor_user_id,
                            task_id=config.get("task_id") or run.input_json.get("task_id"),
                        )
                        result = {
                            "agent_run_id": agent_run.id,
                            "status": agent_run.status,
                            "output": agent_run.output_text,
                        }
                    elif kind == "approval_gate":
                        task_id = str(config.get("task_id") or run.input_json.get("task_id") or "")
                        if not task_id:
                            raise BadRequestError("An approval gate requires task_id.")
                        approval = await ApprovalService(self.session).create(
                            organization_id=organization_id,
                            task_id=task_id,
                            payload=ApprovalCreate(
                                proposed_action=str(
                                    config.get("proposed_action") or "workflow_action"
                                )[:160],
                                target_type="workflow",
                                target_id=definition.id,
                                change_summary=str(config.get("summary") or "")[:2000],
                                payload={"workflow_run_id": run.id, "step_key": key},
                            ),
                            requested_by_user_id=actor_user_id,
                        )
                        step_run.status = "awaiting_approval"
                        step_run.output_json = {"approval_id": approval.id}
                        run.status = "awaiting_approval"
                        await self.session.flush()
                        return
                    elif kind == "tool":
                        result = await self.agents.execute_tool(
                            organization_id=organization_id,
                            agent=await self.agents.get(
                                organization_id=organization_id,
                                agent_id=str(config.get("agent_id") or ""),
                            ),
                            tool=str(config.get("tool") or ""),
                            arguments=config.get("arguments") or {},
                            actor_user_id=actor_user_id,
                            task_id=config.get("task_id") or run.input_json.get("task_id"),
                        )
                    else:
                        raise BadRequestError(f"Unsupported workflow step kind: {kind}")
                    step_run.status = "succeeded"
                    step_run.output_json = result
                    step_run.completed_at = datetime.now(UTC).replace(tzinfo=None)
                    completed.add(key)
                    outputs[key] = result
                except Exception as exc:
                    step_run.status = "failed"
                    step_run.error_message = str(exc)[:2000]
                    step_run.completed_at = datetime.now(UTC).replace(tzinfo=None)
                    run.status = "failed"
                    run.error_message = f"Step {key} failed: {str(exc)[:500]}"
                    await self.session.flush()
                    return
            run.status = "succeeded"
            run.output_json = outputs
            run.completed_at = datetime.now(UTC).replace(tzinfo=None)
        except Exception as exc:
            run.status = "failed"
            run.error_message = str(exc)[:2000]
            run.completed_at = datetime.now(UTC).replace(tzinfo=None)
        await self.session.flush()

    async def resume(self, *, organization_id: str, run_id: str, actor_user_id: str) -> WorkflowRun:
        run = await self.runs.get(organization_id=organization_id, entity_id=run_id)
        if run is None:
            raise NotFoundError("The workflow run was not found.")
        if run.status != "awaiting_approval":
            raise BadRequestError("The workflow run is not waiting for approval.")
        definition = await self._definition(
            organization_id=organization_id, workflow_id=run.workflow_id
        )
        steps = await self.steps.list_for_run(organization_id=organization_id, run_id=run.id)
        pending = next((item for item in steps if item.status == "awaiting_approval"), None)
        if pending is None:
            raise BadRequestError("No approval gate is pending.")
        approval_id = (pending.output_json or {}).get("approval_id")
        if not approval_id:
            raise BadRequestError("The approval gate has no approval record.")
        approval = await ApprovalService(self.session).get_or_404(
            organization_id=organization_id, approval_id=approval_id
        )
        if approval.status is not ApprovalStatus.APPROVED:
            raise BadRequestError("The workflow approval has not been granted.")
        pending.status = "succeeded"
        pending.completed_at = datetime.now(UTC).replace(tzinfo=None)
        run.status = "running"
        await self._execute(
            organization_id=organization_id,
            definition=definition,
            run=run,
            actor_user_id=actor_user_id,
        )
        return run

    async def cancel(self, *, organization_id: str, run_id: str) -> WorkflowRun:
        run = await self.runs.get(organization_id=organization_id, entity_id=run_id)
        if run is None:
            raise NotFoundError("The workflow run was not found.")
        if run.status in {"succeeded", "failed", "cancelled"}:
            raise BadRequestError("The workflow run is already closed.")
        run.status = "cancelled"
        run.completed_at = datetime.now(UTC).replace(tzinfo=None)
        await self.session.flush()
        return run

    async def list_runs(self, *, organization_id: str, limit: int = 50) -> list[WorkflowRun]:
        return await self.runs.list(organization_id=organization_id, limit=limit)
