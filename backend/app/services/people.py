"""Department and employee service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.models.people import Department, Employee
from app.repositories.people import DepartmentRepository, EmployeeRepository
from app.schemas.people import DepartmentCreate, EmployeeCreate
from app.services.validation import require_department, require_employee, require_user


class PeopleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.departments = DepartmentRepository(session)
        self.employees = EmployeeRepository(session)

    async def create_department(
        self, *, organization_id: str, payload: DepartmentCreate
    ) -> Department:
        await require_department(
            self.session,
            organization_id=organization_id,
            department_id=payload.parent_department_id,
        )
        return await self.departments.create(
            organization_id=organization_id, **payload.model_dump()
        )

    async def list_departments(
        self, *, organization_id: str, limit: int = 100, offset: int = 0
    ) -> list[Department]:
        return await self.departments.list(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def get_department(
        self, *, organization_id: str, department_id: str
    ) -> Department:
        department = await self.departments.get(
            organization_id=organization_id, entity_id=department_id
        )
        if department is None:
            raise NotFoundError("The department was not found.")
        return department

    async def create_employee(
        self, *, organization_id: str, payload: EmployeeCreate
    ) -> Employee:
        await require_user(
            self.session, organization_id=organization_id, user_id=payload.user_id
        )
        await require_department(
            self.session,
            organization_id=organization_id,
            department_id=payload.department_id,
        )
        await require_employee(
            self.session,
            organization_id=organization_id,
            employee_id=payload.manager_employee_id,
        )
        return await self.employees.create(
            organization_id=organization_id, **payload.model_dump()
        )

    async def list_employees(
        self,
        *,
        organization_id: str,
        department_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Employee]:
        if department_id is not None:
            return await self.employees.list_for_department(
                organization_id=organization_id,
                department_id=department_id,
                limit=limit,
                offset=offset,
            )
        return await self.employees.list(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def get_employee(self, *, organization_id: str, employee_id: str) -> Employee:
        employee = await self.employees.get(
            organization_id=organization_id, entity_id=employee_id
        )
        if employee is None:
            raise NotFoundError("The employee was not found.")
        return employee
