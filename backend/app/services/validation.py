"""Tenant-aware reference validation used by services."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.collaboration import Document, KnowledgeRecord
from app.models.industrial import Anomaly, IndustrialTag, Machine, ProductionLine, SensorReading
from app.models.integration import ConnectedAccount, Connector, SourceEvent
from app.models.people import Department, Employee
from app.models.user import User
from app.models.work import AIExecution, Task, WorkItem
from app.repositories.collaboration import DocumentRepository, KnowledgeRecordRepository
from app.repositories.industrial import (
    AnomalyRepository,
    IndustrialTagRepository,
    MachineRepository,
    ProductionLineRepository,
    SensorReadingRepository,
)
from app.repositories.integration import (
    ConnectedAccountRepository,
    ConnectorRepository,
    SourceEventRepository,
)
from app.repositories.people import DepartmentRepository, EmployeeRepository
from app.repositories.user import UserRepository
from app.repositories.work import AIExecutionRepository, TaskRepository, WorkItemRepository


async def require_employee(
    session: AsyncSession, *, organization_id: str, employee_id: str | None
) -> Employee | None:
    if employee_id is None:
        return None
    employee = await EmployeeRepository(session).get(
        organization_id=organization_id, entity_id=employee_id
    )
    if employee is None:
        raise NotFoundError("The referenced employee was not found.")
    return employee


async def require_department(
    session: AsyncSession, *, organization_id: str, department_id: str | None
) -> Department | None:
    if department_id is None:
        return None
    department = await DepartmentRepository(session).get(
        organization_id=organization_id, entity_id=department_id
    )
    if department is None:
        raise NotFoundError("The referenced department was not found.")
    return department


async def require_user(
    session: AsyncSession, *, organization_id: str, user_id: str | None
) -> User | None:
    if user_id is None:
        return None
    user = await UserRepository(session).get_for_member(
        organization_id=organization_id, user_id=user_id
    )
    if user is None:
        raise NotFoundError("The referenced user was not found.")
    return user


async def require_work_item(
    session: AsyncSession, *, organization_id: str, work_item_id: str | None
) -> WorkItem | None:
    if work_item_id is None:
        return None
    item = await WorkItemRepository(session).get(
        organization_id=organization_id, entity_id=work_item_id
    )
    if item is None:
        raise NotFoundError("The referenced work item was not found.")
    return item


async def require_task(
    session: AsyncSession, *, organization_id: str, task_id: str | None
) -> Task | None:
    if task_id is None:
        return None
    task = await TaskRepository(session).get(organization_id=organization_id, entity_id=task_id)
    if task is None:
        raise NotFoundError("The referenced task was not found.")
    return task


async def require_ai_execution(
    session: AsyncSession, *, organization_id: str, execution_id: str | None
) -> AIExecution | None:
    if execution_id is None:
        return None
    execution = await AIExecutionRepository(session).get(
        organization_id=organization_id, entity_id=execution_id
    )
    if execution is None:
        raise NotFoundError("The referenced AI execution was not found.")
    return execution


async def require_connector(
    session: AsyncSession, *, organization_id: str, connector_id: str | None
) -> Connector | None:
    if connector_id is None:
        return None
    connector = await ConnectorRepository(session).get(
        organization_id=organization_id, entity_id=connector_id
    )
    if connector is None:
        raise NotFoundError("The referenced connector was not found.")
    return connector


async def require_connected_account(
    session: AsyncSession, *, organization_id: str, account_id: str | None
) -> ConnectedAccount | None:
    if account_id is None:
        return None
    account = await ConnectedAccountRepository(session).get(
        organization_id=organization_id, entity_id=account_id
    )
    if account is None:
        raise NotFoundError("The referenced connected account was not found.")
    return account


async def require_source_event(
    session: AsyncSession, *, organization_id: str, event_id: str | None
) -> SourceEvent | None:
    if event_id is None:
        return None
    event = await SourceEventRepository(session).get(
        organization_id=organization_id, entity_id=event_id
    )
    if event is None:
        raise NotFoundError("The referenced source event was not found.")
    return event


async def require_production_line(
    session: AsyncSession, *, organization_id: str, line_id: str | None
) -> ProductionLine | None:
    if line_id is None:
        return None
    line = await ProductionLineRepository(session).get(
        organization_id=organization_id, entity_id=line_id
    )
    if line is None:
        raise NotFoundError("The referenced production line was not found.")
    return line


async def require_machine(
    session: AsyncSession, *, organization_id: str, machine_id: str | None
) -> Machine | None:
    if machine_id is None:
        return None
    machine = await MachineRepository(session).get(
        organization_id=organization_id, entity_id=machine_id
    )
    if machine is None:
        raise NotFoundError("The referenced machine was not found.")
    return machine


async def require_tag(
    session: AsyncSession, *, organization_id: str, tag_id: str | None
) -> IndustrialTag | None:
    if tag_id is None:
        return None
    tag = await IndustrialTagRepository(session).get(
        organization_id=organization_id, entity_id=tag_id
    )
    if tag is None:
        raise NotFoundError("The referenced industrial tag was not found.")
    return tag


async def require_sensor_reading(
    session: AsyncSession, *, organization_id: str, reading_id: str | None
) -> SensorReading | None:
    if reading_id is None:
        return None
    reading = await SensorReadingRepository(session).get(
        organization_id=organization_id, entity_id=reading_id
    )
    if reading is None:
        raise NotFoundError("The referenced sensor reading was not found.")
    return reading


async def require_anomaly(
    session: AsyncSession, *, organization_id: str, anomaly_id: str | None
) -> Anomaly | None:
    if anomaly_id is None:
        return None
    anomaly = await AnomalyRepository(session).get(
        organization_id=organization_id, entity_id=anomaly_id
    )
    if anomaly is None:
        raise NotFoundError("The referenced anomaly was not found.")
    return anomaly


async def require_document(
    session: AsyncSession, *, organization_id: str, document_id: str | None
) -> Document | None:
    if document_id is None:
        return None
    document = await DocumentRepository(session).get(
        organization_id=organization_id, entity_id=document_id
    )
    if document is None:
        raise NotFoundError("The referenced document was not found.")
    return document


async def require_knowledge_record(
    session: AsyncSession, *, organization_id: str, record_id: str | None
) -> KnowledgeRecord | None:
    if record_id is None:
        return None
    record = await KnowledgeRecordRepository(session).get(
        organization_id=organization_id, entity_id=record_id
    )
    if record is None:
        raise NotFoundError("The referenced knowledge record was not found.")
    return record
