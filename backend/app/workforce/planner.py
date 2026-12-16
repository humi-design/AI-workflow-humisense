"""Deterministic task understanding and planning for AI workforce runs.

Planning stays local and deterministic so a run can proceed without an LLM
provider. No model output can decide tool authorization.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from app.models.platform import AgentDefinition
from app.workforce.contracts import PlanStep, TaskPlan, TaskUnderstanding

_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
_ACTION_WORDS = (
    "prepare",
    "create",
    "send",
    "investigate",
    "summarize",
    "report",
    "notify",
    "assign",
    "update",
    "resolve",
    "analyze",
    "recommend",
)


def _naive(value: datetime) -> datetime:
    return value.replace(tzinfo=None)


def _deadline(text: str) -> datetime | None:
    now = datetime.now(UTC)
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?\b", text)
    if iso:
        try:
            parsed = datetime.fromisoformat(f"{iso.group(1)}T{iso.group(2) or '17:00'}:00+00:00")
            return _naive(parsed)
        except ValueError:
            return None
    relative = re.search(r"\bwithin\s+(\d+)\s+(hour|hours|day|days)\b", text, re.IGNORECASE)
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2).lower()
        return _naive(now + (timedelta(hours=amount) if "hour" in unit else timedelta(days=amount)))
    if re.search(r"\b(eod|end of day|today)\b", text, re.IGNORECASE):
        return _naive(now.replace(hour=17, minute=0, second=0, microsecond=0))
    if re.search(r"\btomorrow\b", text, re.IGNORECASE):
        return _naive((now + timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0))
    weekday = re.search(
        r"\bby\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        text,
        re.IGNORECASE,
    )
    if weekday:
        target = _WEEKDAYS[weekday.group(1).lower()]
        days = (target - now.weekday()) % 7 or 7
        return _naive(
            (now + timedelta(days=days)).replace(hour=17, minute=0, second=0, microsecond=0)
        )
    return None


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def _constraints(text: str) -> list[str]:
    markers = ("must", "do not", "don't", "without", "only", "before", "no ", "never")
    found = []
    for sentence in _sentences(text):
        if any(marker in sentence.lower() for marker in markers):
            found.append(sentence[:300])
    return found[:6]


def _requested_actions(text: str) -> list[str]:
    lowered = text.lower()
    return [word for word in _ACTION_WORDS if re.search(rf"\b{word}", lowered)]


def _intent(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in ("investigate", "root cause", "anomaly", "vibration")):
        return "investigation"
    if any(word in lowered for word in ("maintenance", "repair", "bearing", "lubricat")):
        return "maintenance"
    if any(word in lowered for word in ("report", "summary", "summarize", "brief")):
        return "reporting"
    if any(word in lowered for word in ("email", "message", "send", "reply", "notify")):
        return "communication"
    if any(word in lowered for word in ("analyze", "analysis", "trend", "data quality")):
        return "analysis"
    if any(word in lowered for word in ("production", "line", "output", "throughput")):
        return "production"
    return "general"


def _risk(actions: list[str], requested: list[str]) -> str:
    if any(
        word in requested
        for word in (
            "send_external",
            "purchase",
            "erp",
            "production_plan",
            "approve",
        )
    ):
        return "high"
    if any(word in requested for word in ("create", "update", "notify", "assign")):
        return "medium"
    return "low"


def understand(
    *,
    agent: AgentDefinition,
    input_text: str,
    context: dict[str, Any] | None = None,
) -> TaskUnderstanding:
    context = context or {}
    text = input_text.strip()
    goal = _sentences(text)[0][:500] if _sentences(text) else text[:500]
    intent = _intent(text)
    actions = _requested_actions(text)
    constraints = _constraints(text)
    deadline = _deadline(text)
    requested: list[str] = []

    if "send" in actions or "email" in text.lower():
        requested.append("send_external_communication")
    if "create" in actions or "assign" in actions:
        requested.append("create_task")
    if "update" in actions or "resolve" in actions:
        requested.append("update_work_item")
    if "notify" in actions:
        requested.append("send_notification")

    required: list[str] = ["organization-scoped work context"]
    missing: list[str] = []
    if not context.get("task_id") and not context.get("work_item_id"):
        required.append("task or work item reference")
        if intent in {"investigation", "maintenance", "production"}:
            missing.append("task_id or work_item_id")
    if intent in {"investigation", "maintenance", "production"} and not (
        context.get("machine_id") or context.get("line_id")
    ):
        required.append("machine or production line reference")
        missing.append("machine_id or line_id")
    if "send_external_communication" in requested and not context.get("recipient_email"):
        required.append("recipient email")
        missing.append("recipient_email")

    return TaskUnderstanding(
        goal=goal,
        desired_outcomes=[sentence[:300] for sentence in _sentences(text)[:5]],
        constraints=constraints,
        deadline_at=deadline,
        required_information=required,
        missing_information=missing,
        intent=intent,
        risk_level=_risk(actions, requested),
        requested_actions=requested,
    )


def _allowed(agent: AgentDefinition, tool: str) -> bool:
    return tool in (agent.allowed_tools or [])


def _first_allowed(agent: AgentDefinition, names: tuple[str, ...]) -> str | None:
    return next((name for name in names if _allowed(agent, name)), None)


def build_plan(
    *,
    agent: AgentDefinition,
    understanding: TaskUnderstanding,
    context: dict[str, Any] | None = None,
    max_steps: int = 30,
    max_tool_calls: int = 20,
) -> TaskPlan:
    context = context or {}
    steps: list[PlanStep] = []
    previous: str | None = None
    tool_calls = 0
    skipped: list[str] = []

    def add(
        key: str,
        title: str,
        tool: str | None,
        arguments: dict[str, Any] | None = None,
        *,
        kind: str = "tool",
        requires_approval: bool = False,
        requires_employee: bool = False,
        risk_level: str = "low",
    ) -> bool:
        nonlocal previous, tool_calls
        if kind == "tool" and tool is not None:
            if tool_calls >= max_tool_calls:
                skipped.append(key)
                return False
            tool_calls += 1
        steps.append(
            PlanStep(
                step_key=key,
                title=title,
                kind=kind,  # type: ignore[arg-type]
                tool=tool,
                arguments=arguments or {},
                depends_on=[previous] if previous else [],
                automated=kind == "tool",
                requires_employee=requires_employee,
                requires_approval=requires_approval,
                risk_level=risk_level,
                assigned_employee_id=context.get("assigned_employee_id"),
            )
        )
        previous = key
        return True

    task_id = context.get("task_id")
    work_item_id = context.get("work_item_id")
    if task_id and _allowed(agent, "summarize_task"):
        add("read_context", "Read the linked task", "summarize_task", {"task_id": task_id})
    elif work_item_id and _allowed(agent, "read_work_item"):
        add(
            "read_context",
            "Read the linked work item",
            "read_work_item",
            {"work_item_id": work_item_id},
        )
    elif understanding.intent in {"investigation", "maintenance"} and _allowed(
        agent, "read_anomalies"
    ):
        add(
            "gather_evidence",
            "Read open industrial anomalies",
            "read_anomalies",
            {"limit": 25, "status": "open"},
        )
    elif _allowed(agent, "read_production_summary"):
        add(
            "gather_context",
            "Read production context",
            "read_production_summary",
            {},
        )
    elif _allowed(agent, "search_knowledge"):
        add(
            "search_knowledge",
            "Search approved knowledge",
            "search_knowledge",
            {"query": understanding.goal, "limit": 5},
        )

    if _allowed(agent, "search_knowledge") and not any(
        step.tool == "search_knowledge" for step in steps
    ):
        add(
            "search_knowledge",
            "Search approved knowledge",
            "search_knowledge",
            {"query": understanding.goal, "limit": 5},
        )

    if _allowed(agent, "generate_recommendation"):
        add(
            "recommend",
            "Generate an evidence-backed recommendation",
            "generate_recommendation",
            {"goal": understanding.goal, "intent": understanding.intent},
            risk_level="medium",
        )

    if _allowed(agent, "prepare_report"):
        add(
            "prepare_output",
            "Prepare the requested output",
            "prepare_report",
            {
                "title": understanding.goal[:180],
                "intent": understanding.intent,
                "missing_information": understanding.missing_information,
            },
        )

    if understanding.intent == "communication" and _allowed(agent, "draft_email"):
        add(
            "draft_message",
            "Draft the external message",
            "draft_email",
            {
                "recipient_email": context.get("recipient_email"),
                "subject": understanding.goal[:180],
                "body": understanding.goal,
            },
        )

    if "send_external_communication" in understanding.requested_actions:
        if _allowed(agent, "send_external_communication") and context.get("recipient_email"):
            added = add(
                "send_message",
                "Queue the approved external message",
                "send_external_communication",
                {
                    "recipient_email": context.get("recipient_email"),
                    "subject": context.get("email_subject") or understanding.goal[:180],
                    "body": context.get("email_body") or understanding.goal,
                },
                requires_approval=True,
                risk_level="high",
            )
            if not added:
                add(
                    "confirm_send",
                    "Confirm the external message after the tool budget was reached",
                    None,
                    {"reason": "The external delivery exceeded the agent tool budget."},
                    kind="employee",
                    requires_employee=True,
                    risk_level="high",
                )
        else:
            add(
                "confirm_recipient",
                "Confirm the recipient before external delivery",
                None,
                {"missing_information": "recipient_email"},
                kind="employee",
                requires_employee=True,
                risk_level="high",
            )

    if "create_task" in understanding.requested_actions and _allowed(agent, "create_task"):
        add(
            "create_followup_task",
            "Create the follow-up task",
            "create_task",
            {
                "title": understanding.goal[:255],
                "description": "\n".join(understanding.desired_outcomes)[:2000],
                "assigned_employee_id": context.get("assigned_employee_id"),
                "priority": context.get("priority", "normal"),
            },
            risk_level="medium",
        )

    if (
        "update_work_item" in understanding.requested_actions
        and work_item_id
        and _allowed(agent, "update_work_item")
    ):
        add(
            "update_work",
            "Update the linked work item",
            "update_work_item",
            {
                "work_item_id": work_item_id,
                "status": context.get("work_item_status"),
                "priority": context.get("priority"),
                "assigned_employee_id": context.get("assigned_employee_id"),
            },
            risk_level="medium",
        )

    if "send_notification" in understanding.requested_actions and _allowed(
        agent, "send_notification"
    ):
        add(
            "notify_owner",
            "Notify the responsible owner",
            "send_notification",
            {
                "recipient_user_id": context.get("recipient_user_id"),
                "title": understanding.goal[:180],
                "body": "\n".join(understanding.desired_outcomes)[:1000],
            },
            risk_level="low",
        )

    if skipped and not any(step.requires_employee for step in steps):
        add(
            "manual_review",
            "Route budget-limited work to an employee",
            None,
            {"reason": f"Tool budget reached before: {', '.join(skipped)}."},
            kind="employee",
            requires_employee=True,
            risk_level="medium",
        )

    if understanding.missing_information and not any(step.requires_employee for step in steps):
        add(
            "confirm_information",
            "Confirm missing information with an employee",
            None,
            {"missing_information": understanding.missing_information},
            kind="employee",
            requires_employee=True,
            risk_level="medium",
        )

    if not steps:
        add(
            "manual_review",
            "Route the request to an employee",
            None,
            {"reason": "No authorized automated step matched this request."},
            kind="employee",
            requires_employee=True,
            risk_level="medium",
        )

    if len(steps) > max_steps:
        dropped = steps[max_steps:]
        steps = steps[:max_steps]
        if any(step.requires_employee or step.requires_approval for step in dropped):
            steps[-1] = PlanStep(
                step_key="manual_review",
                title="Route remaining work to an employee",
                kind="employee",
                tool=None,
                arguments={"reason": "The agent step limit was reached."},
                depends_on=[steps[-2].step_key] if len(steps) > 1 else [],
                automated=False,
                requires_employee=True,
                risk_level="medium",
                assigned_employee_id=context.get("assigned_employee_id"),
            )

    automated = sum(1 for step in steps if step.kind == "tool" and not step.requires_employee)
    employee = sum(1 for step in steps if step.requires_employee)
    estimated = (
        "high"
        if any(step.risk_level == "high" for step in steps)
        else ("medium" if any(step.risk_level == "medium" for step in steps) else "low")
    )
    return TaskPlan(
        goal=understanding.goal,
        steps=steps,
        constraints=understanding.constraints,
        missing_information=understanding.missing_information,
        estimated_risk=estimated,
        automation_summary={
            "total_steps": len(steps),
            "automated_steps": automated,
            "employee_steps": employee,
            "approval_steps": sum(1 for step in steps if step.requires_approval),
        },
    )
