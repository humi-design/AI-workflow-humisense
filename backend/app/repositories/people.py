"""Department and employee repositories."""

from __future__ import annotations

from datetime import date

from sqlalchemy import or_, select

from app.models.enums import EmploymentStatus
from app.models.people import Department, Employee
from app.repositories.base import BaseRepository


class DepartmentRepository(BaseRepository[Department]):
    model = Department

    async def get_by_code(self, *, organization_id: str, code: str) -> Department | None:
        stmt = select(Department).where(
            self._tenant_clause(organization_id),
            Department.code == code,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def search(
        self, *, organization_id: str, query: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[Department]:
        conditions = self._scoped_where(organization_id)
        if query:
            pattern = f"%{query.strip()}%"
            conditions.append(or_(Department.name.like(pattern), Department.code.like(pattern)))
        stmt = (
            select(Department)
            .where(*conditions)
            .order_by(Department.name)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(
        self,
        *,
        organization_id: str,
        name: str,
        code: str,
        description: str | None = None,
        parent_department_id: str | None = None,
        is_active: bool = True,
    ) -> Department:
        return await self.add(
            Department(
                organization_id=organization_id,
                name=name,
                code=code,
                description=description,
                parent_department_id=parent_department_id,
                is_active=is_active,
            )
        )


class EmployeeRepository(BaseRepository[Employee]):
    model = Employee

    async def get_by_number(self, *, organization_id: str, employee_number: str) -> Employee | None:
        stmt = select(Employee).where(
            *self._scoped_where(organization_id),
            Employee.employee_number == employee_number,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_email(self, *, organization_id: str, email: str) -> Employee | None:
        stmt = select(Employee).where(
            *self._scoped_where(organization_id),
            Employee.email == email,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_user_id(self, *, organization_id: str, user_id: str) -> Employee | None:
        stmt = select(Employee).where(
            *self._scoped_where(organization_id),
            Employee.user_id == user_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def search(
        self,
        *,
        organization_id: str,
        query: str | None = None,
        department_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Employee]:
        conditions = self._scoped_where(organization_id)
        if query:
            pattern = f"%{query.strip()}%"
            conditions.append(
                or_(
                    Employee.first_name.like(pattern),
                    Employee.last_name.like(pattern),
                    Employee.email.like(pattern),
                    Employee.employee_number.like(pattern),
                )
            )
        if department_id:
            conditions.append(Employee.department_id == department_id)
        stmt = (
            select(Employee)
            .where(*conditions)
            .order_by(Employee.last_name, Employee.first_name)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_for_department(
        self, *, organization_id: str, department_id: str, limit: int = 50, offset: int = 0
    ) -> list[Employee]:
        stmt = (
            select(Employee)
            .where(
                *self._scoped_where(organization_id),
                Employee.department_id == department_id,
            )
            .order_by(Employee.last_name, Employee.first_name)
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create(
        self,
        *,
        organization_id: str,
        employee_number: str,
        first_name: str,
        last_name: str,
        email: str,
        user_id: str | None = None,
        department_id: str | None = None,
        manager_employee_id: str | None = None,
        job_title: str | None = None,
        employment_status: EmploymentStatus = EmploymentStatus.ACTIVE,
        hired_at: date | None = None,
        is_active: bool = True,
    ) -> Employee:
        return await self.add(
            Employee(
                organization_id=organization_id,
                employee_number=employee_number,
                first_name=first_name,
                last_name=last_name,
                email=email,
                user_id=user_id,
                department_id=department_id,
                manager_employee_id=manager_employee_id,
                job_title=job_title,
                employment_status=employment_status,
                hired_at=hired_at,
                is_active=is_active,
            )
        )
