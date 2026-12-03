"""Department and employee routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.people import DepartmentCreate, DepartmentRead, EmployeeCreate, EmployeeRead
from app.services.people import PeopleService

router = APIRouter(tags=["people"])


@router.post(
    "/departments",
    response_model=DepartmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a department",
)
async def create_department(
    payload: DepartmentCreate, principal: PrincipalDep, session: DbSessionDep
) -> DepartmentRead:
    department = await PeopleService(session).create_department(
        organization_id=principal.organization_id, payload=payload
    )
    return DepartmentRead.model_validate(department)


@router.get(
    "/departments", response_model=list[DepartmentRead], summary="List departments"
)
async def list_departments(
    principal: PrincipalDep,
    session: DbSessionDep,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DepartmentRead]:
    departments = await PeopleService(session).list_departments(
        organization_id=principal.organization_id, limit=limit, offset=offset
    )
    return [DepartmentRead.model_validate(item) for item in departments]


@router.get(
    "/departments/{department_id}",
    response_model=DepartmentRead,
    summary="Get a department",
)
async def get_department(
    department_id: str, principal: PrincipalDep, session: DbSessionDep
) -> DepartmentRead:
    department = await PeopleService(session).get_department(
        organization_id=principal.organization_id, department_id=department_id
    )
    return DepartmentRead.model_validate(department)


@router.post(
    "/employees",
    response_model=EmployeeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an employee",
)
async def create_employee(
    payload: EmployeeCreate, principal: PrincipalDep, session: DbSessionDep
) -> EmployeeRead:
    employee = await PeopleService(session).create_employee(
        organization_id=principal.organization_id, payload=payload
    )
    return EmployeeRead.model_validate(employee)


@router.get("/employees", response_model=list[EmployeeRead], summary="List employees")
async def list_employees(
    principal: PrincipalDep,
    session: DbSessionDep,
    department_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[EmployeeRead]:
    employees = await PeopleService(session).list_employees(
        organization_id=principal.organization_id,
        department_id=department_id,
        limit=limit,
        offset=offset,
    )
    return [EmployeeRead.model_validate(item) for item in employees]


@router.get(
    "/employees/{employee_id}", response_model=EmployeeRead, summary="Get an employee"
)
async def get_employee(
    employee_id: str, principal: PrincipalDep, session: DbSessionDep
) -> EmployeeRead:
    employee = await PeopleService(session).get_employee(
        organization_id=principal.organization_id, employee_id=employee_id
    )
    return EmployeeRead.model_validate(employee)
