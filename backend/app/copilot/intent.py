"""Deterministic intent, asset and time-range resolution for the Copilot.

The parser is intentionally auditable: it resolves identifiers against the
authenticated organization and never asks the LLM to decide authorization or
asset scope.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.contracts import Intent, TimeRange
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.models.industrial import IndustrialTag, Machine, ProductionLine
from app.repositories.base import utcnow

_MACHINE_CODE = re.compile(r"\b([A-Z]{1,4}-\d{2,6})\b", re.IGNORECASE)
_LINE = re.compile(r"\bline\s+([A-Za-z0-9_-]{1,20})\b", re.IGNORECASE)
_DATE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_ANAPHORA = re.compile(r"\b(it|this|that|same|its|the machine)\b", re.IGNORECASE)

_ACTION_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("inspection_request", ("inspection", "inspect")),
    ("maintenance_request", ("maintenance request", "maintenance work", "repair request")),
    ("work_order", ("work order", "work-order")),
    ("shift_handover", ("shift handover", "handover report", "shift report")),
    ("incident_report", ("incident report", "incident")),
    ("quality_investigation", ("quality investigation", "quality report")),
    ("email_draft", ("email", "draft email", "send email")),
    ("teams_message", ("teams", "message the team", "chat message")),
    ("escalation", ("escalate", "escalation")),
    ("task_assignment", ("assign task", "create task", "task for")),
)

_ANALYSIS_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("temperature_trend", ("temperature", "temp", "overheat", "heat")),
    ("vibration_trend", ("vibration", "vibrate")),
    ("pressure_trend", ("pressure",)),
    ("anomaly_review", ("anomaly", "abnormal", "unusual", "spike")),
    ("historical_comparison", ("compare", "versus", " vs ", "yesterday", "last week", "change")),
    ("production_performance", ("production", "output", "throughput", "units")),
    ("quality_analysis", ("rejection", "reject", "defect", "scrap", "quality")),
    ("maintenance_review", ("maintenance", "service", "repair")),
    ("document_review", ("sop", "manual", "procedure", "document", "work instruction")),
    ("downtime_review", ("downtime", "stopped", "idle", "breakdown")),
)


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower()).strip()


def _contains(text: str, *needles: str) -> bool:
    return any(needle in text for needle in needles)


class IntentEngine:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def interpret(
        self,
        *,
        organization_id: str,
        question: str,
        context: dict[str, Any] | None = None,
        asset_id: str | None = None,
        production_line_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> Intent:
        text = _normalise(question)
        now = utcnow()
        limitations: list[str] = []
        machine, line, tag, clarification = await self._resolve_scope(
            organization_id=organization_id,
            question=text,
            asset_id=asset_id,
            production_line_id=production_line_id,
        )
        if machine is None and line is None and context:
            previous_asset = context.get("asset_id")
            if previous_asset and _ANAPHORA.search(text):
                machine = await self._machine(organization_id, previous_asset)
                if machine is not None:
                    line = await self._line(organization_id, machine.production_line_id)
        time_range = self._time_range(text, now, start=start, end=end, limitations=limitations)
        intent = self._classify(text)
        action_type = self._action_type(text)
        analysis = [name for name, needles in _ANALYSIS_PATTERNS if _contains(text, *needles)]
        if not analysis:
            analysis = ["anomaly_review"] if intent == "machine_investigation" else []
        sources = self._sources(intent, action_type)
        if (
            machine is None
            and line is None
            and intent
            in {
                "machine_investigation",
                "production_status",
                "quality_analysis",
                "maintenance_status",
            }
        ):
            clarification = clarification or (
                "Which machine or production line should I investigate? "
                "I can only use assets that exist in this organization."
            )
        return Intent(
            intent=intent,
            question=question.strip()[:4000],
            time_range=time_range,
            asset_id=machine.id if machine else None,
            asset_code=machine.code if machine else None,
            asset_name=machine.name if machine else None,
            production_line_id=(
                line.id if line else (machine.production_line_id if machine else None)
            ),
            production_line_code=line.code if line else None,
            tag_id=tag.id if tag else None,
            tag_key=tag.tag_key if tag else None,
            requested_analysis=analysis,
            evidence_sources=sources,
            desired_output="action_draft" if action_type else "investigation",
            action_requested=action_type is not None,
            requested_action_type=action_type,
            clarification_question=clarification,
            confidence="high" if machine or line else "medium",
            limitations=limitations,
        )

    async def _machine(self, organization_id: str, machine_id: str) -> Machine | None:
        return (
            await self.session.execute(
                select(Machine).where(
                    Machine.id == machine_id,
                    Machine.organization_id == organization_id,
                    Machine.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()

    async def _line(self, organization_id: str, line_id: str | None) -> ProductionLine | None:
        if not line_id:
            return None
        return (
            await self.session.execute(
                select(ProductionLine).where(
                    ProductionLine.id == line_id,
                    ProductionLine.organization_id == organization_id,
                    ProductionLine.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()

    async def _resolve_scope(
        self,
        *,
        organization_id: str,
        question: str,
        asset_id: str | None,
        production_line_id: str | None,
    ) -> tuple[Machine | None, ProductionLine | None, IndustrialTag | None, str | None]:
        line: ProductionLine | None = None
        if production_line_id:
            line = await self._line(organization_id, production_line_id)
            if line is None:
                raise NotFoundError("The requested production line was not found.")
        line_match = _LINE.search(question)
        if line is None and line_match:
            value = line_match.group(1)
            line = (
                (
                    await self.session.execute(
                        select(ProductionLine)
                        .where(
                            ProductionLine.organization_id == organization_id,
                            ProductionLine.is_active.is_(True),
                            or_(
                                ProductionLine.code == value,
                                ProductionLine.code == f"L{value}",
                                ProductionLine.name.like(f"%{value}%"),
                            ),
                        )
                        .limit(2)
                    )
                )
                .scalars()
                .first()
            )
        machine: Machine | None = None
        if asset_id:
            machine = await self._machine(organization_id, asset_id)
            if machine is None:
                raise NotFoundError("The requested machine was not found.")
        clarification: str | None = None
        if machine is None:
            machine, clarification = await self._match_machine(organization_id, question)
        if machine is not None and line is None:
            line = await self._line(organization_id, machine.production_line_id)
        tag = await self._match_tag(organization_id, question, machine=machine, line=line)
        return machine, line, tag, clarification

    async def _match_machine(
        self, organization_id: str, question: str
    ) -> tuple[Machine | None, str | None]:
        codes = [match.group(1).upper() for match in _MACHINE_CODE.finditer(question)]
        if codes:
            rows = list(
                (
                    await self.session.execute(
                        select(Machine)
                        .where(
                            Machine.organization_id == organization_id,
                            Machine.is_active.is_(True),
                            Machine.code.in_(codes),
                        )
                        .limit(3)
                    )
                ).scalars()
            )
            if len(rows) == 1:
                return rows[0], None
            if len(rows) > 1:
                return (
                    None,
                    "More than one machine matches that reference. Which machine code do you mean?",
                )
            return None, f"I could not find machine {codes[0]} in this organization."

        rows = list(
            (
                await self.session.execute(
                    select(Machine)
                    .where(
                        Machine.organization_id == organization_id,
                        Machine.is_active.is_(True),
                    )
                    .order_by(Machine.code)
                    .limit(500)
                )
            ).scalars()
        )
        tokens = {
            token for token in re.findall(r"[a-z0-9]{3,}", question) if token not in _STOP_WORDS
        }
        matches = [
            machine
            for machine in rows
            if machine.code.lower() in question
            or (machine.name and machine.name.lower() in question)
            or (tokens and tokens & set(re.findall(r"[a-z0-9]{3,}", machine.name.lower())))
        ]
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            labels = ", ".join(f"{item.code} ({item.name})" for item in matches[:5])
            return (
                None,
                f"More than one machine matches that reference: {labels}. Which one do you mean?",
            )
        return None, None

    async def _match_tag(
        self,
        organization_id: str,
        question: str,
        *,
        machine: Machine | None,
        line: ProductionLine | None,
    ) -> IndustrialTag | None:
        conditions = [
            IndustrialTag.organization_id == organization_id,
            IndustrialTag.is_active.is_(True),
        ]
        if machine is not None:
            conditions.append(IndustrialTag.machine_id == machine.id)
        elif line is not None:
            conditions.append(IndustrialTag.production_line_id == line.id)
        else:
            return None
        tags = list(
            (
                await self.session.execute(select(IndustrialTag).where(*conditions).limit(200))
            ).scalars()
        )
        matches = [
            tag for tag in tags if tag.tag_key.lower() in question or tag.name.lower() in question
        ]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            words = {
                token for token in re.findall(r"[a-z]{4,}", question) if token not in _STOP_WORDS
            }
            matches = [
                tag
                for tag in tags
                if words & set(re.findall(r"[a-z]{4,}", f"{tag.tag_key} {tag.name}".lower()))
            ]
        return matches[0] if len(matches) == 1 else None

    def _time_range(
        self,
        text: str,
        now: datetime,
        *,
        start: datetime | None,
        end: datetime | None,
        limitations: list[str],
    ) -> TimeRange:
        if start is not None or end is not None:
            end_at = end or now
            start_at = start or (end_at - timedelta(hours=24))
            return self._bounded(start_at, end_at, "requested window", "absolute", limitations)
        dates = [
            datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=None)
            for value in _DATE.findall(text)
        ]
        if len(dates) >= 2:
            return self._bounded(
                dates[0],
                dates[1].replace(hour=23, minute=59, second=59),
                "requested dates",
                "absolute",
                limitations,
            )
        if len(dates) == 1:
            return self._bounded(
                dates[0],
                dates[0].replace(hour=23, minute=59, second=59),
                "requested date",
                "absolute",
                limitations,
            )
        if "this shift" in text or "current shift" in text:
            return self._shift(now, previous=False)
        if "previous shift" in text or "last shift" in text:
            return self._shift(now, previous=True)
        if "today" in text:
            return self._bounded(
                now.replace(hour=0, minute=0, second=0, microsecond=0),
                now,
                "today",
                "relative",
                limitations,
            )
        if "yesterday" in text:
            start_at = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            return self._bounded(
                start_at, start_at + timedelta(days=1), "yesterday", "relative", limitations
            )
        match = re.search(r"last\s+(\d{1,3})\s+(hour|hours|day|days|week|weeks)", text)
        if match:
            amount = int(match.group(1))
            unit = match.group(2)
            delta = (
                timedelta(hours=amount)
                if "hour" in unit
                else timedelta(days=amount * (7 if "week" in unit else 1))
            )
            return self._bounded(now - delta, now, f"last {amount} {unit}", "relative", limitations)
        if "last week" in text or "past week" in text:
            return self._bounded(
                now - timedelta(days=7), now, "last 7 days", "relative", limitations
            )
        if "last month" in text:
            return self._bounded(
                now - timedelta(days=30), now, "last 30 days", "relative", limitations
            )
        return self._bounded(
            now - timedelta(hours=24), now, "last 24 hours", "relative", limitations
        )

    def _shift(self, now: datetime, *, previous: bool) -> TimeRange:
        hours = self.settings.copilot_shift_hours
        anchor = now.replace(minute=0, second=0, microsecond=0)
        start_at = anchor - timedelta(hours=anchor.hour % hours)
        if previous:
            start_at -= timedelta(hours=hours)
        end_at = start_at + timedelta(hours=hours)
        if not previous and end_at > now:
            end_at = now
        return TimeRange(
            start=start_at,
            end=end_at,
            label="previous shift" if previous else "current shift",
            kind="relative",
        )

    def _bounded(
        self,
        start_at: datetime,
        end_at: datetime,
        label: str,
        kind: str,
        limitations: list[str],
    ) -> TimeRange:
        if start_at >= end_at:
            start_at, end_at = end_at - timedelta(hours=24), end_at
        maximum = timedelta(days=self.settings.copilot_max_window_days)
        if end_at - start_at > maximum:
            start_at = end_at - maximum
            limitations.append(
                f"The requested period was bounded to {self.settings.copilot_max_window_days} days."
            )
        return TimeRange(start=start_at, end=end_at, label=label, kind=kind)

    def _classify(self, text: str) -> str:
        if _contains(text, "which machines", "which assets", "all machines", "any machine"):
            return "fleet_scan"
        if _contains(
            text,
            "shift handover",
            "handover",
            "summarize the shift",
            "shift summary",
            "previous shift",
        ):
            return "shift_summary"
        if _contains(
            text, "compare", "versus", " vs ", "difference", "change from", "yesterday", "last week"
        ):
            return "historical_comparison"
        if _contains(text, "maintenance", "service due", "inspection pending", "work order"):
            return "maintenance_status"
        if _contains(text, "rejection", "reject", "defect", "scrap", "quality"):
            return "quality_analysis"
        if _contains(
            text, "production status", "output", "throughput", "units produced", "production line"
        ):
            return "production_status"
        if _contains(text, "sop", "manual", "procedure", "work instruction", "document"):
            return "document_question"
        if _contains(
            text,
            "why",
            "what caused",
            "investigate",
            "overheat",
            "abnormal",
            "vibration",
            "anomaly",
        ):
            return "machine_investigation"
        return "general"

    def _action_type(self, text: str) -> str | None:
        if not _contains(
            text, "create", "prepare", "draft", "request", "raise", "assign", "escalate", "send"
        ):
            return None
        for action, needles in _ACTION_PATTERNS:
            if _contains(text, *needles):
                return action
        return None

    def _sources(self, intent: str, action_type: str | None) -> list[str]:
        sources = [
            "asset",
            "historian",
            "ml_findings",
            "production",
            "quality",
            "maintenance",
            "memory",
        ]
        if intent in {"machine_investigation", "document_question", "maintenance_status"}:
            sources.extend(["documents", "previous_investigations"])
        if intent == "shift_summary":
            sources.extend(["shift_handover", "documents", "previous_investigations"])
        if intent in {"production_status", "fleet_scan"}:
            sources.extend(["previous_investigations"])
        if action_type:
            sources.extend(["documents", "previous_investigations"])
        return list(dict.fromkeys(sources))


_STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "what",
    "why",
    "how",
    "this",
    "that",
    "from",
    "have",
    "has",
    "was",
    "were",
    "machine",
    "production",
    "line",
    "today",
    "yesterday",
    "last",
    "show",
    "tell",
    "about",
    "please",
    "status",
    "check",
    "create",
    "prepare",
    "draft",
    "request",
    "inspection",
    "maintenance",
    "report",
    "issue",
    "increase",
    "increased",
    "decrease",
    "decreased",
    "compare",
    "current",
    "history",
    "historical",
    "data",
    "reading",
    "readings",
}
