"""Department and employee service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, NotFoundError
from app.models.people import Department, Employee
from app.repositories.people import DepartmentRepository, EmployeeRepository
from app.schemas.people import DepartmentCreate, DepartmentUpdate, EmployeeCreate, EmployeeUpdate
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
        self,
        *,
        organization_id: str,
        query: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Department]:
        return await self.departments.search(
            organization_id=organization_id, query=query, limit=limit, offset=offset
        )

    async def update_department(
        self,
        *,
        organization_id: str,
        department_id: str,
        payload: DepartmentUpdate,
    ) -> Department:
        department = await self.get_department(
            organization_id=organization_id, department_id=department_id
        )
        if payload.parent_department_id == department.id:
            raise BadRequestError("A department cannot be its own parent.")
        await require_department(
            self.session,
            organization_id=organization_id,
            department_id=payload.parent_department_id,
        )
        return await self.departments.update(
            department, payload.model_dump(exclude_unset=True)
        )

    async def delete_department(
        self, *, organization_id: str, department_id: str
    ) -> None:
        department = await self.get_department(
            organization_id=organization_id, department_id=department_id
        )
        department.is_active = False
        await self.session.flush()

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
        query: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Employee]:
        return await self.employees.search(
            organization_id=organization_id,
            query=query,
            department_id=department_id,
            limit=limit,
            offset=offset,
        )

    async def update_employee(
        self,
        *,
        organization_id: str,
        employee_id: str,
        payload: EmployeeUpdate,
    ) -> Employee:
        employee = await self.get_employee(
            organization_id=organization_id, employee_id=employee_id
        )
        values = payload.model_dump(exclude_unset=True)
        if "user_id" in values:
            await require_user(
                self.session, organization_id=organization_id, user_id=values["user_id"]
            )
        if "department_id" in values:
            await require_department(
                self.session,
                organization_id=organization_id,
                department_id=values["department_id"],
            )
        if "manager_employee_id" in values:
            if values["manager_employee_id"] == employee.id:
                raise BadRequestError("An employee cannot manage themselves.")
            await require_employee(
                self.session,
                organization_id=organization_id,
                employee_id=values["manager_employee_id"],
            )
        return await self.employees.update(employee, values)

    async def delete_employee(
        self, *, organization_id: str, employee_id: str
    ) -> None:
        employee = await self.get_employee(
            organization_id=organization_id, employee_id=employee_id
        )
        employee.is_active = False
        await self.employees.soft_delete(employee)

    async def get_employee(self, *, organization_id: str, employee_id: str) -> Employee:
        employee = await self.employees.get(
            organization_id=organization_id, entity_id=employee_id
        )
        if employee is None:
            raise NotFoundError("The employee was not found.")
        return employee
