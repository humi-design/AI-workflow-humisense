"""LLM provider, agent and workflow routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbSessionDep, SettingsDep, require_permission
from app.core.errors import BadRequestError
from app.core.logging import get_request_id
from app.core.metrics import METRICS
from app.llm.base import ChatMessage, ChatRole, LLMRequest
from app.schemas.ai_platform import (
    AgentCreate,
    AgentRunRequest,
    LLMCompleteRequest,
    LLMProviderCreate,
    LLMProviderRotateKey,
    LLMProviderUpdate,
    LLMRoutingPolicyCreate,
    LLMRoutingPolicyUpdate,
    WorkflowCreate,
    WorkflowRunRequest,
)
from app.security import Principal
from app.services.agents import AgentService
from app.services.llm_gateway import LLMGateway, LLMProviderService, LLMRoutingPolicyService
from app.services.operations import AuditService
from app.services.permissions import AI_MANAGE, AI_READ
from app.services.workflows import WorkflowService

router = APIRouter(tags=["ai"])
AIReader = Annotated[Principal, Depends(require_permission(AI_READ))]
AIManager = Annotated[Principal, Depends(require_permission(AI_MANAGE))]


def _run_read(run: Any) -> dict[str, Any]:
    return {
        "id": run.id,
        "agent_id": run.agent_id,
        "status": run.status,
        "input_text": run.input_text,
        "output_text": run.output_text,
        "error_code": run.error_code,
        "error_message": run.error_message,
        "trace_id": run.trace_id,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "metadata_json": run.metadata_json,
        "created_at": run.created_at,
    }


def _step_read(step: Any) -> dict[str, Any]:
    return {
        "id": step.id,
        "step_number": step.step_number,
        "tool": step.tool,
        "status": step.status,
        "input_json": step.input_json,
        "output_json": step.output_json,
        "error_message": step.error_message,
        "created_at": step.created_at,
    }


def _workflow_run_read(run: Any) -> dict[str, Any]:
    return {
        "id": run.id,
        "workflow_id": run.workflow_id,
        "status": run.status,
        "input_json": run.input_json,
        "output_json": run.output_json,
        "error_message": run.error_message,
        "trace_id": run.trace_id,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
    }


@router.get("/ai/models", summary="List configured LLM models and capabilities")
async def list_llm_models(
    principal: AIReader, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    return await LLMProviderService(session, settings=settings).models(
        organization_id=principal.organization_id
    )


@router.get("/ai/providers", summary="List LLM providers")
async def list_llm_providers(
    principal: AIReader, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    return await LLMProviderService(session, settings=settings).list(
        organization_id=principal.organization_id
    )


@router.post("/ai/providers", status_code=status.HTTP_201_CREATED, summary="Create an LLM provider")
async def create_llm_provider(
    payload: LLMProviderCreate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await LLMProviderService(session, settings=settings).create(
        organization_id=principal.organization_id,
        provider=payload.provider,
        model=payload.model,
        api_key=payload.api_key,
        base_url=payload.base_url,
        enabled=payload.enabled,
        is_default=payload.is_default,
        input_cost_per_million=payload.input_cost_per_million,
        output_cost_per_million=payload.output_cost_per_million,
        monthly_token_limit=payload.monthly_token_limit,
        allowed_models=payload.allowed_models,
        max_output_tokens=payload.max_output_tokens,
        temperature=payload.temperature,
        timeout_seconds=payload.timeout_seconds,
        retry_policy=payload.retry_policy,
        actor_user_id=principal.user_id,
    )


@router.patch("/ai/providers/{provider_id}", summary="Update an LLM provider")
async def update_llm_provider(
    provider_id: str,
    payload: LLMProviderUpdate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await LLMProviderService(session, settings=settings).update(
        organization_id=principal.organization_id,
        provider_id=provider_id,
        values=payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )


@router.post("/ai/providers/{provider_id}/rotate-key", summary="Rotate an LLM provider API key")
async def rotate_llm_provider_key(
    provider_id: str,
    payload: LLMProviderRotateKey,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await LLMProviderService(session, settings=settings).rotate_key(
        organization_id=principal.organization_id,
        provider_id=provider_id,
        api_key=payload.api_key,
    )


@router.delete(
    "/ai/providers/{provider_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an LLM provider",
)
async def delete_llm_provider(
    provider_id: str,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> None:
    await LLMProviderService(session, settings=settings).delete(
        organization_id=principal.organization_id, provider_id=provider_id
    )


@router.post("/ai/providers/{provider_id}/test", summary="Test an LLM provider")
async def test_llm_provider(
    provider_id: str,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await LLMProviderService(session, settings=settings).test(
        organization_id=principal.organization_id, provider_id=provider_id
    )


@router.get("/ai/routing-policies", summary="List LLM routing policies")
async def list_routing_policies(
    principal: AIReader, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    return await LLMRoutingPolicyService(session, settings=settings).list(
        organization_id=principal.organization_id
    )


@router.post(
    "/ai/routing-policies",
    status_code=status.HTTP_201_CREATED,
    summary="Create an LLM routing policy",
)
async def create_routing_policy(
    payload: LLMRoutingPolicyCreate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await LLMRoutingPolicyService(session, settings=settings).create(
        organization_id=principal.organization_id,
        values=payload.model_dump(exclude_unset=True),
        actor_user_id=principal.user_id,
    )


@router.patch("/ai/routing-policies/{policy_id}", summary="Update an LLM routing policy")
async def update_routing_policy(
    policy_id: str,
    payload: LLMRoutingPolicyUpdate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await LLMRoutingPolicyService(session, settings=settings).update(
        organization_id=principal.organization_id,
        policy_id=policy_id,
        values=payload.model_dump(exclude_unset=True),
    )


@router.delete(
    "/ai/routing-policies/{policy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an LLM routing policy",
)
async def delete_routing_policy(
    policy_id: str,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> None:
    await LLMRoutingPolicyService(session, settings=settings).delete(
        organization_id=principal.organization_id, policy_id=policy_id
    )


@router.get("/ai/usage", summary="LLM usage summary")
async def llm_usage(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
    days: int = Query(default=30, ge=1, le=365),
) -> list[dict[str, Any]]:
    return await LLMGateway(session, settings=settings).usage_summary(
        organization_id=principal.organization_id, days=days
    )


@router.get("/ai/usage/events", summary="LLM usage event log")
async def llm_usage_events(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    return await LLMGateway(session, settings=settings).usage_events(
        organization_id=principal.organization_id, days=days, limit=limit
    )


@router.post("/ai/complete", summary="Run a provider-independent completion")
async def complete(
    payload: LLMCompleteRequest,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    messages: list[ChatMessage] = []
    for item in payload.messages:
        try:
            role = ChatRole(str(item.get("role")))
        except ValueError as exc:
            raise BadRequestError(
                "Each message role must be system, user, assistant or tool."
            ) from exc
        content = str(item.get("content") or "").strip()
        if not content:
            raise BadRequestError("Message content cannot be empty.")
        messages.append(ChatMessage(role=role, content=content[:20000]))
    response = await LLMGateway(session, settings=settings).complete(
        organization_id=principal.organization_id,
        request=LLMRequest(
            messages=messages,
            model=payload.model,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            response_format=payload.response_format,
            json_schema=payload.json_schema,
        ),
        operation="api_completion",
        operation_type=payload.operation_type,
        user_id=principal.user_id,
    )
    await AuditService(session).record(
        organization_id=principal.organization_id,
        action="ai.completion",
        entity_type="llm_completion",
        actor_user_id=principal.user_id,
        after={
            "provider": response.provider,
            "model": response.model,
            "operation_type": payload.operation_type,
            "prompt_tokens": response.usage.prompt_tokens,
            "completion_tokens": response.usage.completion_tokens,
            "cost_micros": response.cost_micros,
        },
        request_id=get_request_id(),
    )
    return {
        "provider": response.provider,
        "model": response.model,
        "content": response.content,
        "usage": response.usage.model_dump(),
        "cost_micros": response.cost_micros,
        "finish_reason": response.finish_reason,
        "duration_ms": response.duration_ms,
        "attempt_count": response.attempt_count,
        "fallback_from": response.fallback_from,
        "provider_changed": response.provider_changed,
    }


@router.get("/agents", summary="List agents")
async def list_agents(
    principal: AIReader, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    return await AgentService(session, settings=settings).list(
        organization_id=principal.organization_id
    )


@router.post("/agents", status_code=status.HTTP_201_CREATED, summary="Create an agent")
async def create_agent(
    payload: AgentCreate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await AgentService(session, settings=settings).create(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )


@router.post("/agents/{agent_id}/runs", status_code=status.HTTP_201_CREATED, summary="Run an agent")
async def run_agent(
    agent_id: str,
    payload: AgentRunRequest,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    run = await AgentService(session, settings=settings).run(
        organization_id=principal.organization_id,
        agent_id=agent_id,
        payload=payload,
        actor_user_id=principal.user_id,
        task_id=payload.task_id,
    )
    METRICS.increment("humisense_agent_runs_total", {"status": run.status})
    return _run_read(run)


@router.get("/agents/runs", summary="List agent runs")
async def list_agent_runs(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    runs = await AgentService(session, settings=settings).list_runs(
        organization_id=principal.organization_id, limit=limit
    )
    return [_run_read(run) for run in runs]


@router.get("/agents/runs/{run_id}/steps", summary="List agent run steps")
async def list_agent_steps(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> list[dict[str, Any]]:
    steps = await AgentService(session, settings=settings).steps_for(
        organization_id=principal.organization_id, run_id=run_id
    )
    return [_step_read(step) for step in steps]


@router.post("/agents/runs/{run_id}/cancel", summary="Cancel an agent run")
async def cancel_agent_run(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    run = await AgentService(session, settings=settings).cancel(
        organization_id=principal.organization_id, run_id=run_id
    )
    return _run_read(run)


@router.get("/workflows", summary="List workflows")
async def list_workflows(
    principal: AIReader, session: DbSessionDep, settings: SettingsDep
) -> list[dict[str, Any]]:
    return await WorkflowService(session, settings=settings).list(
        organization_id=principal.organization_id
    )


@router.post("/workflows", status_code=status.HTTP_201_CREATED, summary="Create a workflow")
async def create_workflow(
    payload: WorkflowCreate,
    principal: AIManager,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    return await WorkflowService(session, settings=settings).create(
        organization_id=principal.organization_id,
        payload=payload,
        actor_user_id=principal.user_id,
    )


@router.post(
    "/workflows/{workflow_id}/runs",
    status_code=status.HTTP_201_CREATED,
    summary="Start a workflow run",
)
async def start_workflow(
    workflow_id: str,
    payload: WorkflowRunRequest,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    run = await WorkflowService(session, settings=settings).start(
        organization_id=principal.organization_id,
        workflow_id=workflow_id,
        payload=payload.input,
        actor_user_id=principal.user_id,
    )
    METRICS.increment("humisense_workflow_runs_total", {"status": run.status})
    return _workflow_run_read(run)


@router.get("/workflows/runs", summary="List workflow runs")
async def list_workflow_runs(
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    runs = await WorkflowService(session, settings=settings).list_runs(
        organization_id=principal.organization_id, limit=limit
    )
    return [_workflow_run_read(run) for run in runs]


@router.post("/workflows/runs/{run_id}/resume", summary="Resume a workflow after approval")
async def resume_workflow(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    run = await WorkflowService(session, settings=settings).resume(
        organization_id=principal.organization_id,
        run_id=run_id,
        actor_user_id=principal.user_id,
    )
    return _workflow_run_read(run)


@router.post("/workflows/runs/{run_id}/cancel", summary="Cancel a workflow run")
async def cancel_workflow(
    run_id: str,
    principal: AIReader,
    session: DbSessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    run = await WorkflowService(session, settings=settings).cancel(
        organization_id=principal.organization_id, run_id=run_id
    )
    return _workflow_run_read(run)
