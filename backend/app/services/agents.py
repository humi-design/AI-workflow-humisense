"""Tenant-scoped agent registry and bounded tool execution.

Agents may read, summarize and draft. Consequential actions are converted into
approval requests and are never executed directly. PLC writes are always
denied. Every run and tool step is recorded with a trace id.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, ForbiddenError, NotFoundError
from app.llm.base import ChatMessage, ChatRole, LLMRequest
from app.models.platform import AgentDefinition, AgentRun, AgentRunStep
from app.repositories.collaboration import KnowledgeRecordRepository
from app.repositories.platform import (
    AgentDefinitionRepository,
    AgentRunRepository,
    AgentRunStepRepository,
)
from app.schemas.ai_platform import AgentCreate, AgentRunRequest
from app.schemas.work import ApprovalCreate, TaskCreate
from app.services.llm_gateway import LLMGateway
from app.services.work import ApprovalService, TaskService
from app.workforce.registry import tool_spec, validate_tool_arguments

logger = logging.getLogger(__name__)

CONSEQUENTIAL_TOOLS = {
    "send_external_communication",
    "modify_erp_record",
    "issue_purchase_order",
    "change_production_plan",
    "approve_expense",
    "assign_consequential_work",
}
ALWAYS_DENIED_TOOLS = {"plc_write", "machine_control", "raw_sql", "shell"}
READ_TOOLS = {
    "summarize_task",
    "search_knowledge",
    "draft_response",
    "create_task",
    "request_approval",
}


class AgentService:
    def __init__(self, session: AsyncSession, *, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.agents = AgentDefinitionRepository(session)
        self.runs = AgentRunRepository(session)
        self.steps = AgentRunStepRepository(session)
        self.gateway = LLMGateway(session, settings=settings)

    def to_read(self, agent: AgentDefinition) -> dict[str, Any]:
        return {
            "id": agent.id,
            "key": agent.key,
            "name": agent.name,
            "description": agent.description,
            "provider": agent.provider,
            "model": agent.model,
            "allowed_tools": agent.allowed_tools,
            "denied_tools": agent.denied_tools,
            "enabled": agent.enabled,
            "max_steps": agent.max_steps,
            "created_at": agent.created_at,
        }

    async def list(self, *, organization_id: str) -> list[dict[str, Any]]:
        return [
            self.to_read(item)
            for item in await self.agents.list(organization_id=organization_id, limit=100)
        ]

    async def create(
        self, *, organization_id: str, payload: AgentCreate, actor_user_id: str
    ) -> dict[str, Any]:
        if await self.agents.get_by_key(organization_id=organization_id, key=payload.key):
            raise BadRequestError("An agent with this key already exists.")
        denied = set(payload.denied_tools) | ALWAYS_DENIED_TOOLS
        agent = await self.agents.add(
            AgentDefinition(
                organization_id=organization_id,
                key=payload.key,
                name=payload.name,
                description=payload.description,
                system_prompt=payload.system_prompt,
                provider=payload.provider,
                model=payload.model,
                allowed_tools=[tool for tool in payload.allowed_tools if tool not in denied],
                denied_tools=sorted(denied),
                enabled=payload.enabled,
                max_steps=payload.max_steps,
                created_by_user_id=actor_user_id,
            )
        )
        return self.to_read(agent)

    async def get(self, *, organization_id: str, agent_id: str) -> AgentDefinition:
        agent = await self.agents.get(organization_id=organization_id, entity_id=agent_id)
        if agent is None:
            raise NotFoundError("The agent was not found.")
        return agent

    async def execute_tool(
        self,
        *,
        organization_id: str,
        agent: AgentDefinition,
        tool: str,
        arguments: dict[str, Any],
        actor_user_id: str,
        task_id: str | None = None,
    ) -> dict[str, Any]:
        if tool in ALWAYS_DENIED_TOOLS or tool in agent.denied_tools:
            raise ForbiddenError("This tool is permanently denied for agents.")
        if tool not in agent.allowed_tools:
            raise ForbiddenError("This tool is not allowed for the selected agent.")
        spec = tool_spec(tool)
        if spec is not None:
            validate_tool_arguments(spec, arguments)
        if tool in CONSEQUENTIAL_TOOLS:
            if not task_id:
                raise BadRequestError(
                    "A task_id is required to request approval for a consequential action."
                )
            approval = await ApprovalService(self.session).create(
                organization_id=organization_id,
                task_id=task_id,
                payload=ApprovalCreate(
                    proposed_action=tool,
                    target_type="agent_action",
                    target_id=agent.id,
                    change_summary=str(arguments.get("summary") or tool)[:2000],
                    payload={"tool": tool, "arguments": arguments, "agent_id": agent.id},
                ),
                requested_by_user_id=actor_user_id,
            )
            return {
                "requires_approval": True,
                "approval_id": approval.id,
                "status": approval.status.value,
            }
        if tool == "create_task":
            task = await TaskService(self.session).create(
                organization_id=organization_id,
                payload=TaskCreate(
                    title=str(arguments.get("title") or "Agent-created task")[:255],
                    description=str(arguments.get("description") or ""),
                    metadata_json={"created_by_agent_id": agent.id},
                ),
                created_by_user_id=actor_user_id,
            )
            return {"task_id": task.id, "status": task.status.value}
        if tool == "request_approval":
            if not task_id:
                raise BadRequestError("A task_id is required.")
            approval = await ApprovalService(self.session).create(
                organization_id=organization_id,
                task_id=task_id,
                payload=ApprovalCreate(
                    proposed_action=str(arguments.get("proposed_action") or "agent_request")[:160],
                    target_type="agent_action",
                    target_id=agent.id,
                    change_summary=str(arguments.get("summary") or "")[:2000],
                    payload={"agent_id": agent.id, "arguments": arguments},
                ),
                requested_by_user_id=actor_user_id,
            )
            return {"approval_id": approval.id, "status": approval.status.value}
        if tool == "search_knowledge":
            rows = await KnowledgeRecordRepository(self.session).search(
                organization_id=organization_id,
                query=str(arguments.get("query") or ""),
                limit=min(10, int(arguments.get("limit", 5))),
            )
            return {
                "records": [
                    {"id": row.id, "title": row.title, "summary": row.summary or row.content[:500]}
                    for row in rows
                ]
            }
        if tool == "summarize_task":
            if not task_id:
                raise BadRequestError("A task_id is required.")
            task = await TaskService(self.session).get_or_404(
                organization_id=organization_id, task_id=task_id
            )
            return {"task_id": task.id, "title": task.title, "description": task.description}
        if tool == "draft_response":
            response = await self.gateway.complete(
                organization_id=organization_id,
                request=LLMRequest(
                    messages=[
                        ChatMessage(role=ChatRole.SYSTEM, content=agent.system_prompt),
                        ChatMessage(
                            role=ChatRole.USER,
                            content=f"Draft a response using this context: {arguments}",
                        ),
                    ],
                ),
                operation="agent_tool",
                user_id=actor_user_id,
            )
            return {
                "draft": response.content,
                "provider": response.provider,
                "model": response.model,
            }
        raise BadRequestError("The requested tool is not implemented.")

    async def run(
        self,
        *,
        organization_id: str,
        agent_id: str,
        payload: AgentRunRequest,
        actor_user_id: str,
        task_id: str | None = None,
    ) -> AgentRun:
        agent = await self.get(organization_id=organization_id, agent_id=agent_id)
        if not agent.enabled:
            raise BadRequestError("The agent is disabled.")
        if len(payload.tool_calls) > agent.max_steps:
            raise BadRequestError("The run exceeds the agent's maximum step count.")
        run = await self.runs.add(
            AgentRun(
                organization_id=organization_id,
                agent_id=agent.id,
                status="running",
                input_text=payload.input_text,
                trace_id=uuid.uuid4().hex,
                requested_by_user_id=actor_user_id,
                started_at=datetime.now(UTC).replace(tzinfo=None),
                metadata_json={"task_id": task_id},
            )
        )
        tool_outputs: list[dict[str, Any]] = []
        try:
            for index, call in enumerate(payload.tool_calls, start=1):
                tool = str(call.get("tool") or "")
                arguments = call.get("arguments") or {}
                if not isinstance(arguments, dict):
                    raise BadRequestError("Tool arguments must be an object.")
                step = await self.steps.add(
                    AgentRunStep(
                        organization_id=organization_id,
                        run_id=run.id,
                        step_number=index,
                        tool=tool,
                        status="running",
                        input_json=arguments,
                    )
                )
                try:
                    result = await self.execute_tool(
                        organization_id=organization_id,
                        agent=agent,
                        tool=tool,
                        arguments=arguments,
                        actor_user_id=actor_user_id,
                        task_id=task_id,
                    )
                except Exception as exc:
                    step.status = "failed"
                    step.error_message = str(exc)[:1000]
                    raise
                step.status = "succeeded"
                step.output_json = result
                tool_outputs.append({"tool": tool, "result": result})
            response = await self.gateway.complete(
                organization_id=organization_id,
                request=LLMRequest(
                    messages=[
                        ChatMessage(role=ChatRole.SYSTEM, content=agent.system_prompt),
                        ChatMessage(
                            role=ChatRole.USER,
                            content=(
                                f"Input:\n{payload.input_text}\n\n"
                                f"Tool results:\n{tool_outputs}\n\n"
                                "Summarize the outcome. Do not claim a machine failure or "
                                "execute an action."
                            ),
                        ),
                    ],
                    model=agent.model,
                ),
                provider=agent.provider,
                operation="agent_run",
                user_id=actor_user_id,
            )
            run.status = "succeeded"
            run.output_text = response.content[:20000]
            run.metadata_json = {
                **run.metadata_json,
                "provider": response.provider,
                "model": response.model,
                "total_tokens": response.usage.total_tokens,
            }
        except Exception as exc:
            run.status = "failed"
            run.error_code = type(exc).__name__
            run.error_message = str(exc)[:2000]
            logger.warning(
                "agent_run_failed",
                extra={"event": "agent_run_failed", "agent_id": agent.id, "run_id": run.id},
            )
        finally:
            run.completed_at = datetime.now(UTC).replace(tzinfo=None)
            await self.session.flush()
        return run

    async def cancel(self, *, organization_id: str, run_id: str) -> AgentRun:
        run = await self.runs.get(organization_id=organization_id, entity_id=run_id)
        if run is None:
            raise NotFoundError("The agent run was not found.")
        if run.status in {"succeeded", "failed", "cancelled"}:
            raise BadRequestError("The agent run is already closed.")
        run.status = "cancelled"
        run.completed_at = datetime.now(UTC).replace(tzinfo=None)
        await self.session.flush()
        return run

    async def list_runs(self, *, organization_id: str, limit: int = 50) -> list[AgentRun]:
        return await self.runs.list(organization_id=organization_id, limit=limit)

    async def steps_for(self, *, organization_id: str, run_id: str) -> list[AgentRunStep]:
        return await self.steps.list_for_run(organization_id=organization_id, run_id=run_id)
