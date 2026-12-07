"""Department and employee routes."""

from __future__ import annotations

from fastapi import APIRouter, Query, Response, status

from app.api.deps import DbSessionDep, PrincipalDep
from app.schemas.people import (
    DepartmentCreate,
    DepartmentRead,
    DepartmentUpdate,
    EmployeeCreate,
    EmployeeRead,
    EmployeeUpdate,
)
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
    q: str | None = Query(default=None, max_length=160),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[DepartmentRead]:
    departments = await PeopleService(session).list_departments(
        organization_id=principal.organization_id,
        query=q,
        limit=limit,
        offset=offset,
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


@router.patch(
    "/departments/{department_id}",
    response_model=DepartmentRead,
    summary="Update a department",
)
async def update_department(
    department_id: str,
    payload: DepartmentUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> DepartmentRead:
    department = await PeopleService(session).update_department(
        organization_id=principal.organization_id,
        department_id=department_id,
        payload=payload,
    )
    return DepartmentRead.model_validate(department)


@router.delete(
    "/departments/{department_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive a department",
)
async def delete_department(
    department_id: str, principal: PrincipalDep, session: DbSessionDep
) -> Response:
    await PeopleService(session).delete_department(
        organization_id=principal.organization_id, department_id=department_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
    q: str | None = Query(default=None, max_length=160),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[EmployeeRead]:
    employees = await PeopleService(session).list_employees(
        organization_id=principal.organization_id,
        department_id=department_id,
        query=q,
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


@router.patch(
    "/employees/{employee_id}",
    response_model=EmployeeRead,
    summary="Update an employee",
)
async def update_employee(
    employee_id: str,
    payload: EmployeeUpdate,
    principal: PrincipalDep,
    session: DbSessionDep,
) -> EmployeeRead:
    employee = await PeopleService(session).update_employee(
        organization_id=principal.organization_id,
        employee_id=employee_id,
        payload=payload,
    )
    return EmployeeRead.model_validate(employee)


@router.delete(
    "/employees/{employee_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate an employee",
)
async def delete_employee(
    employee_id: str, principal: PrincipalDep, session: DbSessionDep
) -> Response:
    await PeopleService(session).delete_employee(
        organization_id=principal.organization_id, employee_id=employee_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
