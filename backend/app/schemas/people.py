"""Department and employee contracts."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import EmailStr, Field

from app.models.enums import EmploymentStatus
from app.schemas.common import APIModel


class DepartmentCreate(APIModel):
    name: str = Field(min_length=1, max_length=160)
    code: str = Field(min_length=1, max_length=64)
    description: str | None = None
    parent_department_id: str | None = None
    is_active: bool = True


class DepartmentUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    code: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = None
    parent_department_id: str | None = None
    is_active: bool | None = None


class DepartmentRead(APIModel):
    id: str
    organization_id: str
    name: str
    code: str
    description: str | None = None
    parent_department_id: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class EmployeeCreate(APIModel):
    employee_number: str = Field(min_length=1, max_length=64)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    user_id: str | None = None
    department_id: str | None = None
    manager_employee_id: str | None = None
    job_title: str | None = Field(default=None, max_length=120)
    employment_status: EmploymentStatus = EmploymentStatus.ACTIVE
    hired_at: date | None = None
    is_active: bool = True


class EmployeeUpdate(APIModel):
    employee_number: str | None = Field(default=None, min_length=1, max_length=64)
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    email: EmailStr | None = None
    user_id: str | None = None
    department_id: str | None = None
    manager_employee_id: str | None = None
    job_title: str | None = Field(default=None, max_length=120)
    employment_status: EmploymentStatus | None = None
    hired_at: date | None = None
    is_active: bool | None = None


class EmployeeRead(APIModel):
    id: str
    organization_id: str
    employee_number: str
    first_name: str
    last_name: str
    email: str
    user_id: str | None = None
    department_id: str | None = None
    manager_employee_id: str | None = None
    job_title: str | None = None
    employment_status: EmploymentStatus
    hired_at: date | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None
