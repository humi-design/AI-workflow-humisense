"""Idempotent, development-only demo data.

Every record is clearly marked as simulated. Production environments refuse to
run this module.
"""

from __future__ import annotations

import random
import shutil
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_ROOT, Settings
from app.core.errors import BadRequestError
from app.models.collaboration import Conversation, Message
from app.models.enums import (
    AnomalySeverity,
    AnomalyStatus,
    ApprovalStatus,
    ConnectorStatus,
    EmploymentStatus,
    MachineStatus,
    MembershipStatus,
    NotificationStatus,
    ProductionLineStatus,
    ReadingQuality,
    TagDataType,
    TaskStatus,
    WorkItemPriority,
    WorkItemStatus,
)
from app.models.industrial import Anomaly, IndustrialTag, Machine, ProductionLine, SensorReading
from app.models.membership import OrganizationMembership
from app.models.operations import Notification
from app.models.organization import Organization
from app.models.people import Department, Employee
from app.models.user import User
from app.models.work import Approval, Task, WorkItem
from app.repositories.base import utcnow
from app.repositories.identity import UserRoleRepository
from app.repositories.organization import OrganizationRepository
from app.schemas.collaboration import KnowledgeRecordCreate
from app.schemas.integration import ConnectorCreate
from app.security.passwords import hash_password
from app.services.collaboration import DocumentService, KnowledgeService
from app.services.connectors import ConnectorService
from app.services.permissions import ensure_default_roles

DEMO_SLUG = "humisense-manufacturing-demo"
DEMO_PASSWORD = "DemoPass!2345"

DEPARTMENTS = [
    ("Production", "PROD"),
    ("Maintenance", "MAINT"),
    ("Quality", "QUAL"),
    ("Purchase", "PURC"),
    ("Stores", "STOR"),
    ("Sales", "SALES"),
    ("Finance", "FIN"),
    ("Engineering", "ENG"),
]

USERS = [
    ("owner@humisense.demo", "Olivia Owner", "owner", "Organization Owner", "PROD"),
    ("admin@humisense.demo", "Adam Admin", "admin", "Organization Admin", "PROD"),
    (
        "production.manager@humisense.demo",
        "Priya Production",
        "operator",
        "Production Manager",
        "PROD",
    ),
    (
        "maintenance.engineer@humisense.demo",
        "Marco Maintenance",
        "operator",
        "Maintenance Engineer",
        "MAINT",
    ),
    ("quality.engineer@humisense.demo", "Quinn Quality", "approver", "Quality Engineer", "QUAL"),
    ("purchase.manager@humisense.demo", "Pia Purchase", "member", "Purchase Manager", "PURC"),
    ("operator@humisense.demo", "Omar Operator", "operator", "Machine Operator", "PROD"),
    ("viewer@humisense.demo", "Vera Viewer", "member", "Read-only Viewer", "PROD"),
]

MACHINES = [
    ("L3", "Assembly Line 3", "M-301", "Fastening Station 3B", "fastening", MachineStatus.RUNNING),
    ("L3", "Assembly Line 3", "M-302", "Torque Cell 3C", "fastening", MachineStatus.RUNNING),
    ("PRESS", "Press Shop", "M-401", "Hydraulic Press 02", "press", MachineStatus.RUNNING),
    ("PRESS", "Press Shop", "M-402", "Hydraulic Press 04", "press", MachineStatus.MAINTENANCE),
    ("PACK", "Packaging", "M-501", "Case Packer 01", "packaging", MachineStatus.IDLE),
]

TAGS = [
    ("temperature", "Temperature", "degC", 65.0, 2.0),
    ("pressure", "Pressure", "bar", 4.2, 0.15),
    ("vibration", "Vibration", "mm/s", 1.8, 0.25),
    ("motor_current", "Motor current", "A", 12.5, 0.6),
    ("production_count", "Production count", "units", 120.0, 4.0),
]


def _simulated() -> dict[str, object]:
    return {"simulated": True, "source": "humisense-demo-seed"}


async def _delete_demo(session: AsyncSession, settings: Settings) -> None:
    organization = await OrganizationRepository(session).get_by_slug(DEMO_SLUG)
    if organization is None:
        return
    root = Path(settings.document_storage_path)
    root = (root if root.is_absolute() else BACKEND_ROOT / root).resolve()
    target = (root / organization.id).resolve()
    if target.exists() and root in target.parents:
        shutil.rmtree(target)
    await session.execute(delete(Organization).where(Organization.id == organization.id))
    await session.commit()


async def seed_demo(
    session: AsyncSession,
    *,
    settings: Settings,
    reset: bool = False,
) -> str:
    if settings.environment == "production":
        raise BadRequestError("Demo seeding is disabled in production.")
    if reset:
        await _delete_demo(session, settings)
    existing = await OrganizationRepository(session).get_by_slug(DEMO_SLUG)
    if existing is not None:
        return existing.id

    now = utcnow()
    organization = Organization(
        name="Humisense Manufacturing Demo",
        slug=DEMO_SLUG,
        brand_name="Humisense Manufacturing Demo",
        brand_primary_color="#0f766e",
        is_active=True,
    )
    session.add(organization)
    await session.flush()
    roles = await ensure_default_roles(session, organization_id=organization.id)

    departments: dict[str, Department] = {}
    for name, code in DEPARTMENTS:
        department = Department(
            organization_id=organization.id,
            name=name,
            code=code,
            description=f"Demo {name} department.",
        )
        session.add(department)
        departments[code] = department
    await session.flush()

    users: list[User] = []
    employees: list[Employee] = []
    for index, (email, name, role_slug, title, department_code) in enumerate(USERS):
        user = User(
            organization_id=organization.id,
            email=email,
            hashed_password=hash_password(DEMO_PASSWORD),
            full_name=name,
            is_active=True,
            email_verified_at=now,
        )
        session.add(user)
        await session.flush()
        session.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                status=MembershipStatus.ACTIVE,
            )
        )
        await UserRoleRepository(session).assign(
            organization_id=organization.id,
            user_id=user.id,
            role_id=roles[role_slug].id,
        )
        employee = Employee(
            organization_id=organization.id,
            user_id=user.id,
            department_id=departments[department_code].id,
            employee_number=f"DEMO-{index + 1:03d}",
            first_name=name.split()[0],
            last_name=name.split()[-1],
            email=email,
            job_title=title,
            employment_status=EmploymentStatus.ACTIVE,
            hired_at=(now - timedelta(days=400 + index * 30)).date(),
            is_active=True,
        )
        session.add(employee)
        users.append(user)
        employees.append(employee)
    await session.flush()

    from app.services.workforce import WorkforceService

    await WorkforceService(session, settings=settings).ensure_default_agents(
        organization_id=organization.id, actor_user_id=users[0].id
    )

    lines: dict[str, ProductionLine] = {}
    machines: list[Machine] = []
    for line_code, line_name, machine_code, machine_name, machine_type, status in MACHINES:
        line = lines.get(line_code)
        if line is None:
            line = ProductionLine(
                organization_id=organization.id,
                code=line_code,
                name=line_name,
                site="Detroit Demo Plant",
                status=ProductionLineStatus.ACTIVE,
                metadata_json=_simulated(),
            )
            session.add(line)
            await session.flush()
            lines[line_code] = line
        machine = Machine(
            organization_id=organization.id,
            production_line_id=line.id,
            code=machine_code,
            name=machine_name,
            machine_type=machine_type,
            status=status,
            metadata_json=_simulated(),
        )
        session.add(machine)
        machines.append(machine)
    await session.flush()

    tags: list[IndustrialTag] = []
    for machine in machines:
        for key, name, unit, _baseline, _spread in TAGS:
            tag = IndustrialTag(
                organization_id=organization.id,
                machine_id=machine.id,
                production_line_id=machine.production_line_id,
                tag_key=f"{machine.code}.{key}",
                name=f"{machine.name} {name}",
                data_type=TagDataType.NUMERIC,
                unit=unit,
                sampling_interval_seconds=60,
                metadata_json=_simulated(),
            )
            session.add(tag)
            tags.append(tag)
    await session.flush()

    random.seed(42)
    for tag in tags:
        key = tag.tag_key.rsplit(".", 1)[-1]
        baseline, spread = next((item[3], item[4]) for item in TAGS if item[0] == key)
        for point in range(30):
            drift = point * spread * 0.015 if key == "temperature" else 0.0
            value = baseline + random.uniform(-spread, spread) + drift
            session.add(
                SensorReading(
                    organization_id=organization.id,
                    tag_id=tag.id,
                    value_float=round(value, 4),
                    quality=ReadingQuality.GOOD,
                    recorded_at=now - timedelta(minutes=30 - point),
                    ingested_at=now - timedelta(minutes=30 - point),
                    metadata_json=_simulated(),
                )
            )
    await session.flush()

    anomaly_tag = next(tag for tag in tags if tag.tag_key == "M-301.temperature")
    session.add(
        Anomaly(
            organization_id=organization.id,
            tag_id=anomaly_tag.id,
            machine_id=anomaly_tag.machine_id,
            anomaly_type="temperature_drift",
            severity=AnomalySeverity.HIGH,
            score=0.87,
            detected_at=now - timedelta(minutes=18),
            status=AnomalyStatus.OPEN,
            description="SIMULATED: fastening station temperature is drifting above baseline.",
            metadata_json=_simulated(),
        )
    )

    work_specs = [
        (
            "MQTT-DEMO-1",
            "Temperature drift on Fastening Station 3B",
            WorkItemStatus.IN_PROGRESS,
            WorkItemPriority.URGENT,
            "Quality",
            "M-301",
            employees[2],
        ),
        (
            "EMAIL-DEMO-1",
            "Supplier certificate missing for alloy batch A-1842",
            WorkItemStatus.AWAITING_APPROVAL,
            WorkItemPriority.HIGH,
            "Compliance",
            None,
            employees[4],
        ),
        (
            "ERP-DEMO-1",
            "Preventive maintenance window for Press 02",
            WorkItemStatus.TRIAGED,
            WorkItemPriority.NORMAL,
            "Maintenance",
            "M-401",
            employees[3],
        ),
        (
            "TEAMS-DEMO-1",
            "Night shift handover notes need review",
            WorkItemStatus.NEW,
            WorkItemPriority.LOW,
            "Operations",
            None,
            None,
        ),
        (
            "OPCUA-DEMO-1",
            "Energy spike on compressor bank C",
            WorkItemStatus.BLOCKED,
            WorkItemPriority.HIGH,
            "Energy",
            None,
            employees[3],
        ),
    ]
    for record_id, title, status, priority, category, machine_code, employee in work_specs:
        session.add(
            WorkItem(
                organization_id=organization.id,
                source="demo",
                source_record_id=record_id,
                title=title,
                description=f"SIMULATED demo work item: {title}",
                assigned_employee_id=employee.id if employee else None,
                priority=priority,
                category=category,
                status=status,
                due_at=now + timedelta(hours=4),
                metadata_json={
                    **_simulated(),
                    "machine_code": machine_code,
                    "ai_recommendation": "Review the evidence and decide the next action.",
                },
            )
        )
    await session.flush()

    tasks: list[Task] = []
    task_specs = [
        (
            "Investigate fastening temperature drift",
            TaskStatus.AWAITING_APPROVAL,
            WorkItemPriority.URGENT,
            employees[2],
            True,
        ),
        (
            "Review supplier certificate exception",
            TaskStatus.ASSIGNED,
            WorkItemPriority.HIGH,
            employees[4],
            True,
        ),
        (
            "Schedule Press 02 maintenance",
            TaskStatus.NEW,
            WorkItemPriority.NORMAL,
            employees[3],
            False,
        ),
        (
            "Close night shift handover",
            TaskStatus.COMPLETED,
            WorkItemPriority.LOW,
            employees[6],
            False,
        ),
    ]
    for title, status, priority, employee, approval in task_specs:
        task = Task(
            organization_id=organization.id,
            created_by_user_id=users[0].id,
            assigned_employee_id=employee.id,
            title=title,
            description=f"SIMULATED demo task: {title}",
            status=status,
            priority=priority,
            requires_approval=approval,
            due_at=now + timedelta(days=1),
            metadata_json=_simulated(),
        )
        session.add(task)
        tasks.append(task)
    await session.flush()

    session.add(
        Approval(
            organization_id=organization.id,
            task_id=tasks[0].id,
            requested_by_user_id=users[2].id,
            proposed_action="pause_line",
            target_type="production_line",
            target_id=lines["L3"].id,
            change_summary="SIMULATED: pause Line 3 for calibration.",
            payload={"simulated": True, "line": "L3"},
            status=ApprovalStatus.PENDING,
            expires_at=now + timedelta(hours=8),
        )
    )
    session.add(
        Approval(
            organization_id=organization.id,
            task_id=tasks[1].id,
            requested_by_user_id=users[4].id,
            proposed_action="release_batch",
            target_type="batch",
            target_id="A-1842",
            change_summary="SIMULATED: release alloy batch without certificate.",
            payload={"simulated": True, "batch": "A-1842"},
            status=ApprovalStatus.PENDING,
            expires_at=now - timedelta(hours=1),
        )
    )
    await session.flush()

    for user in users[:5]:
        session.add(
            Notification(
                organization_id=organization.id,
                recipient_user_id=user.id,
                notification_type="demo",
                title="SIMULATED: demo notification",
                body="This notification is sample data from the local demo seed.",
                status=NotificationStatus.UNREAD,
                metadata_json=_simulated(),
            )
        )

    conversation = Conversation(
        organization_id=organization.id,
        created_by_user_id=users[2].id,
        title="SIMULATED: Line 3 temperature investigation",
        metadata_json=_simulated(),
    )
    session.add(conversation)
    await session.flush()
    for sequence, content in enumerate(
        [
            "SIMULATED: The temperature trend started after the tool change.",
            "SIMULATED: I have attached the last 30 readings for review.",
        ],
        start=1,
    ):
        session.add(
            Message(
                organization_id=organization.id,
                conversation_id=conversation.id,
                sender_user_id=users[2].id,
                sequence=sequence,
                role="user" if sequence == 1 else "assistant",
                content=content,
                metadata_json=_simulated(),
            )
        )
    await session.flush()

    document_service = DocumentService(session, settings=settings)
    first_doc = await document_service.upload(
        organization_id=organization.id,
        data=(
            b"SIMULATED maintenance note\n"
            b"Check the fastening station calibration after every tool change.\n"
            b"Escalate temperature drift above 4 percent to the quality engineer.\n"
        ),
        filename="maintenance-note.txt",
        content_type="text/plain",
        title="SIMULATED: Fastening station maintenance note",
        document_type="procedure",
        work_item_id=None,
        task_id=tasks[0].id,
        uploaded_by_user_id=users[3].id,
    )
    await document_service.upload(
        organization_id=organization.id,
        data=(
            b"SIMULATED quality certificate register\n"
            b"Batch A-1842 certificate is outstanding. Hold the batch.\n"
        ),
        filename="quality-register.csv",
        content_type="text/csv",
        title="SIMULATED: Quality certificate register",
        document_type="register",
        work_item_id=None,
        task_id=None,
        uploaded_by_user_id=users[4].id,
    )
    await KnowledgeService(session).create(
        organization_id=organization.id,
        payload=KnowledgeRecordCreate(
            title="SIMULATED: Fastening temperature drift playbook",
            content=(
                "When temperature drifts above the upper control limit, pause the station, "
                "verify tool calibration and compare readings with the maintenance log."
            ),
            summary="A demo knowledge record for the temperature drift workflow.",
            knowledge_type="playbook",
            source="demo",
            source_record_id="KB-DEMO-1",
            tags=["temperature", "maintenance", "line-3"],
            status="active",
            document_id=first_doc.id,
            metadata_json=_simulated(),
        ),
    )
    await KnowledgeService(session).create(
        organization_id=organization.id,
        payload=KnowledgeRecordCreate(
            title="SIMULATED: Supplier certificate exception",
            content="Never release a quarantined batch without the supplier certificate.",
            knowledge_type="policy",
            source="demo",
            source_record_id="KB-DEMO-2",
            tags=["quality", "compliance"],
            status="active",
            metadata_json=_simulated(),
        ),
    )

    connector_service = ConnectorService(session, settings=settings)
    await connector_service.create_connector(
        organization_id=organization.id,
        actor_user_id=users[0].id,
        payload=ConnectorCreate(
            name="Demo CSV — production events",
            connector_type="csv",
            status=ConnectorStatus.ACTIVE,
            description="SIMULATED CSV connector for local ingestion testing.",
            config={
                "source": "demo-csv",
                "event_type": "demo.row",
                "id_field": "id",
                "title_field": "title",
                "description_field": "description",
                "occurred_at_field": "occurred_at",
            },
        ),
    )
    await connector_service.create_connector(
        organization_id=organization.id,
        actor_user_id=users[0].id,
        payload=ConnectorCreate(
            name="Canary historian — credentials required",
            connector_type="canary",
            status=ConnectorStatus.INACTIVE,
            description="Canary adapter is implemented; a customer historian is required.",
            config={"tags": ["M-301.temperature"]},
        ),
    )
    await connector_service.create_connector(
        organization_id=organization.id,
        actor_user_id=users[0].id,
        payload=ConnectorCreate(
            name="Webhook — local test receiver",
            connector_type="webhook",
            status=ConnectorStatus.ACTIVE,
            description="Signed webhook receiver for local test events.",
            config={"source": "demo-webhook", "event_type": "demo.webhook"},
            webhook_secret="demo-webhook-secret-change-me",
        ),
    )
    await session.commit()
    return organization.id
