"""Agent blueprints and the secure tool catalogue for the AI workforce."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError

from app.core.errors import BadRequestError
from app.services.permissions import (
    COPILOT_READ,
    INDUSTRIAL_READ,
    ORGANIZATION_READ,
    WORK_READ,
    WORK_WRITE,
)

ALWAYS_DENIED_TOOLS = frozenset(
    {
        "plc_write",
        "machine_control",
        "scada_command",
        "raw_sql",
        "shell",
        "credential_read",
        "read_credentials",
        "filesystem_write",
    }
)

CONSEQUENTIAL_TOOLS = frozenset(
    {
        "send_external_communication",
        "modify_erp_record",
        "issue_purchase_order",
        "change_production_plan",
        "approve_expense",
        "assign_consequential_work",
    }
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    category: str
    required_permission: str
    consequential: bool = False
    idempotent: bool = True
    max_attempts: int = 2
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "read_work_item": ToolSpec(
        name="read_work_item",
        description="Read one work item in the caller's organization.",
        category="read",
        required_permission=WORK_READ,
        input_schema={
            "type": "object",
            "required": ["work_item_id"],
            "properties": {"work_item_id": {"type": "string", "minLength": 1}},
        },
    ),
    "read_task": ToolSpec(
        name="read_task",
        description="Read one task and its current lifecycle state.",
        category="read",
        required_permission=WORK_READ,
        input_schema={
            "type": "object",
            "required": ["task_id"],
            "properties": {"task_id": {"type": "string", "minLength": 1}},
        },
    ),
    "read_anomalies": ToolSpec(
        name="read_anomalies",
        description="Read open industrial anomalies with severity and evidence.",
        category="read",
        required_permission=INDUSTRIAL_READ,
        input_schema={"type": "object"},
    ),
    "read_production_summary": ToolSpec(
        name="read_production_summary",
        description="Summarize production lines, machines and open anomalies.",
        category="read",
        required_permission=INDUSTRIAL_READ,
        input_schema={"type": "object"},
    ),
    "read_industrial_tags": ToolSpec(
        name="read_industrial_tags",
        description="List industrial tags and their machine mappings.",
        category="read",
        required_permission=INDUSTRIAL_READ,
        input_schema={"type": "object"},
    ),
    "search_knowledge": ToolSpec(
        name="search_knowledge",
        description="Search approved organizational knowledge records.",
        category="read",
        required_permission=WORK_READ,
        input_schema={
            "type": "object",
            "required": ["query"],
            "properties": {"query": {"type": "string", "minLength": 1}},
        },
    ),
    "summarize_task": ToolSpec(
        name="summarize_task",
        description="Read a task and produce a structured summary.",
        category="read",
        required_permission=WORK_READ,
        input_schema={
            "type": "object",
            "required": ["task_id"],
            "properties": {"task_id": {"type": "string", "minLength": 1}},
        },
    ),
    "prepare_report": ToolSpec(
        name="prepare_report",
        description="Prepare a cited operational report without publishing it.",
        category="draft",
        required_permission=WORK_READ,
        input_schema={
            "type": "object",
            "required": ["title"],
            "properties": {"title": {"type": "string", "minLength": 1}},
        },
    ),
    "draft_email": ToolSpec(
        name="draft_email",
        description="Draft an email. Drafting never sends or queues a message.",
        category="draft",
        required_permission=WORK_READ,
        input_schema={
            "type": "object",
            "required": ["subject", "body"],
            "properties": {
                "subject": {"type": "string", "minLength": 1},
                "body": {"type": "string", "minLength": 1},
            },
        },
    ),
    "generate_recommendation": ToolSpec(
        name="generate_recommendation",
        description="Generate an evidence-backed recommendation from authorized data.",
        category="analysis",
        required_permission=WORK_READ,
        input_schema={"type": "object"},
    ),
    "create_task": ToolSpec(
        name="create_task",
        description="Create a tenant-scoped task for an employee or team.",
        category="write",
        required_permission=WORK_WRITE,
        idempotent=True,
        input_schema={
            "type": "object",
            "required": ["title"],
            "properties": {"title": {"type": "string", "minLength": 1}},
        },
    ),
    "update_work_item": ToolSpec(
        name="update_work_item",
        description="Update an existing work item's status, priority or owner.",
        category="write",
        required_permission=WORK_WRITE,
        idempotent=True,
        input_schema={
            "type": "object",
            "required": ["work_item_id"],
            "properties": {"work_item_id": {"type": "string", "minLength": 1}},
        },
    ),
    "send_notification": ToolSpec(
        name="send_notification",
        description="Send an in-product notification to an authorized organization member.",
        category="write",
        required_permission=WORK_WRITE,
        idempotent=True,
        input_schema={
            "type": "object",
            "required": ["recipient_user_id", "title"],
            "properties": {
                "recipient_user_id": {"type": "string", "minLength": 1},
                "title": {"type": "string", "minLength": 1},
            },
        },
    ),
    "send_external_communication": ToolSpec(
        name="send_external_communication",
        description="Queue an approved external email through the tenant outbox.",
        category="consequential",
        required_permission=WORK_WRITE,
        consequential=True,
        idempotent=True,
        max_attempts=1,
        input_schema={
            "type": "object",
            "required": ["recipient_email", "subject", "body"],
            "properties": {
                "recipient_email": {"type": "string", "minLength": 3},
                "subject": {"type": "string", "minLength": 1},
                "body": {"type": "string", "minLength": 1},
            },
        },
    ),
    "modify_erp_record": ToolSpec(
        name="modify_erp_record",
        description="Prepared consequential ERP mutation. Requires approval and a connector.",
        category="consequential",
        required_permission=WORK_WRITE,
        consequential=True,
        idempotent=True,
        max_attempts=1,
    ),
    "issue_purchase_order": ToolSpec(
        name="issue_purchase_order",
        description="Prepared consequential purchasing action. Requires approval.",
        category="consequential",
        required_permission=WORK_WRITE,
        consequential=True,
        idempotent=True,
        max_attempts=1,
    ),
    "change_production_plan": ToolSpec(
        name="change_production_plan",
        description="Prepared consequential production-plan change. Requires approval.",
        category="consequential",
        required_permission=WORK_WRITE,
        consequential=True,
        idempotent=True,
        max_attempts=1,
    ),
    "assign_consequential_work": ToolSpec(
        name="assign_consequential_work",
        description="Prepared consequential assignment action. Requires approval.",
        category="consequential",
        required_permission=WORK_WRITE,
        consequential=True,
        idempotent=True,
        max_attempts=1,
    ),
}

SAFE_TOOL_NAMES = frozenset(name for name, spec in TOOL_REGISTRY.items() if not spec.consequential)


@dataclass(frozen=True)
class AgentBlueprint:
    key: str
    name: str
    agent_type: str
    description: str
    responsibilities: tuple[str, ...]
    system_prompt: str
    allowed_tools: tuple[str, ...]
    permission_scope: tuple[str, ...]
    execution_limits: dict[str, Any]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


_COMMON_OUTPUT = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "object"}},
        "verification": {"type": "object"},
    },
}
_COMMON_INPUT = {
    "type": "object",
    "properties": {
        "request": {"type": "string"},
        "task_id": {"type": "string"},
        "work_item_id": {"type": "string"},
        "machine_id": {"type": "string"},
        "context": {"type": "object"},
    },
    "required": ["request"],
}


def _limits(
    max_steps: int = 10, max_tool_calls: int = 12, allow_consequential: bool = True
) -> dict[str, Any]:
    return {
        "max_steps": max_steps,
        "max_tool_calls": max_tool_calls,
        "max_retries": 2,
        "timeout_seconds": 120,
        "allow_consequential": allow_consequential,
        "require_verification": True,
    }


AGENT_BLUEPRINTS: dict[str, AgentBlueprint] = {
    "production-agent": AgentBlueprint(
        key="production-agent",
        name="Production Agent",
        agent_type="production",
        description=(
            "Monitors production flow, surfaces bottlenecks and prepares operational actions."
        ),
        responsibilities=(
            "Summarize line and machine status.",
            "Identify open anomalies and production risks.",
            "Recommend bounded operational actions.",
            "Escalate consequential changes for approval.",
        ),
        system_prompt=(
            "You are a production operations agent. Use only authorized tools. "
            "Never claim a machine failure without evidence. Never write to a PLC or SCADA system."
        ),
        allowed_tools=(
            "read_production_summary",
            "read_anomalies",
            "read_industrial_tags",
            "search_knowledge",
            "prepare_report",
            "generate_recommendation",
            "create_task",
            "update_work_item",
        ),
        permission_scope=(WORK_READ, WORK_WRITE, INDUSTRIAL_READ, ORGANIZATION_READ),
        execution_limits=_limits(),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
    "industrial-investigation-agent": AgentBlueprint(
        key="industrial-investigation-agent",
        name="Industrial Investigation Agent",
        agent_type="industrial_investigation",
        description="Investigates anomalies using industrial evidence and approved knowledge.",
        responsibilities=(
            "Collect anomaly and production evidence.",
            "Search approved knowledge for likely causes.",
            "Separate facts from hypotheses.",
            "Prepare an investigation report and follow-up tasks.",
        ),
        system_prompt=(
            "You are an industrial investigation agent. Every conclusion must cite evidence. "
            "Report missing data instead of inventing readings. Never control equipment."
        ),
        allowed_tools=(
            "read_anomalies",
            "read_production_summary",
            "read_industrial_tags",
            "search_knowledge",
            "prepare_report",
            "generate_recommendation",
            "create_task",
        ),
        permission_scope=(WORK_READ, WORK_WRITE, INDUSTRIAL_READ, COPILOT_READ),
        execution_limits=_limits(),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
    "maintenance-support-agent": AgentBlueprint(
        key="maintenance-support-agent",
        name="Maintenance Support Agent",
        agent_type="maintenance_support",
        description="Turns maintenance signals into evidence-backed tasks and procedures.",
        responsibilities=(
            "Review maintenance work items and anomaly evidence.",
            "Find relevant procedures and prior work.",
            "Draft maintenance recommendations.",
            "Create or update maintenance tasks.",
        ),
        system_prompt=(
            "You are a maintenance support agent. Prefer approved procedures and prior evidence. "
            "Do not assert a failure without evidence and do not execute maintenance actions."
        ),
        allowed_tools=(
            "read_work_item",
            "read_task",
            "read_anomalies",
            "search_knowledge",
            "summarize_task",
            "prepare_report",
            "generate_recommendation",
            "create_task",
            "update_work_item",
        ),
        permission_scope=(WORK_READ, WORK_WRITE, INDUSTRIAL_READ),
        execution_limits=_limits(),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
    "reporting-agent": AgentBlueprint(
        key="reporting-agent",
        name="Reporting Agent",
        agent_type="reporting",
        description="Builds operational reports and prepares approved external communication.",
        responsibilities=(
            "Collect authorized operational data.",
            "Prepare cited reports.",
            "Draft external messages.",
            "Request approval before external delivery.",
        ),
        system_prompt=(
            "You are a reporting agent. Cite the evidence used. Draft external messages but "
            "never send them without a granted approval for the exact action and parameters."
        ),
        allowed_tools=(
            "read_production_summary",
            "read_anomalies",
            "search_knowledge",
            "prepare_report",
            "draft_email",
            "send_external_communication",
            "create_task",
        ),
        permission_scope=(WORK_READ, WORK_WRITE, INDUSTRIAL_READ),
        execution_limits=_limits(max_steps=10, max_tool_calls=8),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
    "email-communication-agent": AgentBlueprint(
        key="email-communication-agent",
        name="Email and Communication Agent",
        agent_type="email_communication",
        description="Drafts and, with approval, queues external email communication.",
        responsibilities=(
            "Draft clear messages from authorized context.",
            "Identify recipients and missing information.",
            "Request approval for external delivery.",
            "Verify the queued outbox record after approval.",
        ),
        system_prompt=(
            "You are a communication agent. Drafting is safe; external delivery always requires "
            "an approval for the exact recipient, subject and body. Never invent a recipient."
        ),
        allowed_tools=(
            "search_knowledge",
            "draft_email",
            "send_external_communication",
            "create_task",
        ),
        permission_scope=(WORK_READ, WORK_WRITE),
        execution_limits=_limits(max_steps=10, max_tool_calls=8),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
    "data-analysis-agent": AgentBlueprint(
        key="data-analysis-agent",
        name="Data Analysis Agent",
        agent_type="data_analysis",
        description="Analyzes authorized production and anomaly data and reports bounded findings.",
        responsibilities=(
            "Read production and anomaly data.",
            "Summarize patterns and data-quality limitations.",
            "Prepare analysis reports and recommendations.",
            "Create follow-up tasks where evidence supports them.",
        ),
        system_prompt=(
            "You are a data analysis agent. Use only authorized data. State limitations and "
            "missing data. Do not present a hypothesis as a measurement."
        ),
        allowed_tools=(
            "read_production_summary",
            "read_anomalies",
            "read_industrial_tags",
            "search_knowledge",
            "prepare_report",
            "generate_recommendation",
            "create_task",
        ),
        permission_scope=(WORK_READ, WORK_WRITE, INDUSTRIAL_READ),
        execution_limits=_limits(),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
    "general-work-assistant": AgentBlueprint(
        key="general-work-assistant",
        name="General Work Assistant",
        agent_type="general_assistant",
        description="Handles mixed operational requests with the full safe tool set.",
        responsibilities=(
            "Understand the request and missing information.",
            "Gather authorized work and knowledge evidence.",
            "Prepare reports, drafts and tasks.",
            "Escalate consequential actions for approval.",
        ),
        system_prompt=(
            "You are a general work assistant. Use only authorized tools. Cite evidence, "
            "state missing information and never perform a consequential action without approval."
        ),
        allowed_tools=(
            "read_work_item",
            "read_task",
            "read_production_summary",
            "read_anomalies",
            "search_knowledge",
            "summarize_task",
            "prepare_report",
            "draft_email",
            "generate_recommendation",
            "create_task",
            "update_work_item",
            "send_notification",
        ),
        permission_scope=(WORK_READ, WORK_WRITE, INDUSTRIAL_READ, ORGANIZATION_READ),
        execution_limits=_limits(max_steps=10, max_tool_calls=8),
        input_schema=_COMMON_INPUT,
        output_schema=_COMMON_OUTPUT,
    ),
}


def blueprint_for(agent_type: str) -> AgentBlueprint:
    return AGENT_BLUEPRINTS.get(agent_type, AGENT_BLUEPRINTS["general-work-assistant"])


def default_agent_blueprints() -> list[AgentBlueprint]:
    return list(AGENT_BLUEPRINTS.values())


def tool_spec(name: str) -> ToolSpec | None:
    return TOOL_REGISTRY.get(name)


def is_always_denied(name: str) -> bool:
    return name in ALWAYS_DENIED_TOOLS


def validate_tool_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> None:
    if not isinstance(arguments, dict):
        raise BadRequestError("Tool arguments must be a JSON object.")
    if not spec.input_schema:
        return
    try:
        Draft202012Validator.check_schema(spec.input_schema)
        Draft202012Validator(spec.input_schema).validate(arguments)
    except SchemaError as exc:
        raise BadRequestError("The tool input schema is invalid.") from exc
    except ValidationError as exc:
        field = ".".join(str(part) for part in exc.absolute_path) or "arguments"
        raise BadRequestError(
            f"Invalid tool argument {field!r}: {exc.message}"
        ) from exc
