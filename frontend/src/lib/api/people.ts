import { apiFetch } from "./client";
import { getAuthHeaders } from "./session";

export interface ApiDepartment {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  description: string | null;
  parent_department_id: string | null;
  is_active: boolean;
  created_at: string;
}

export interface ApiEmployee {
  id: string;
  organization_id: string;
  employee_number: string;
  first_name: string;
  last_name: string;
  email: string;
  user_id: string | null;
  department_id: string | null;
  manager_employee_id: string | null;
  job_title: string | null;
  employment_status: "active" | "on_leave" | "terminated";
  is_active: boolean;
  created_at: string;
}

export async function fetchDepartments(q?: string): Promise<ApiDepartment[]> {
  const search = q ? `?q=${encodeURIComponent(q)}&limit=200` : "?limit=200";
  return apiFetch<ApiDepartment[]>(`/departments${search}`, { headers: getAuthHeaders() });
}

export async function createDepartment(payload: {
  name: string;
  code: string;
  description?: string;
}): Promise<ApiDepartment> {
  return apiFetch<ApiDepartment>("/departments", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function updateDepartment(
  departmentId: string,
  payload: Partial<{ name: string; code: string; description: string | null; is_active: boolean }>,
): Promise<ApiDepartment> {
  return apiFetch<ApiDepartment>(`/departments/${departmentId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function archiveDepartment(departmentId: string): Promise<void> {
  await apiFetch(`/departments/${departmentId}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}

export async function fetchEmployees(params?: {
  q?: string;
  departmentId?: string;
}): Promise<ApiEmployee[]> {
  const search = new URLSearchParams({ limit: "200" });
  if (params?.q) search.set("q", params.q);
  if (params?.departmentId) search.set("department_id", params.departmentId);
  return apiFetch<ApiEmployee[]>(`/employees?${search.toString()}`, {
    headers: getAuthHeaders(),
  });
}

export async function createEmployee(payload: {
  employee_number: string;
  first_name: string;
  last_name: string;
  email: string;
  department_id?: string;
  job_title?: string;
}): Promise<ApiEmployee> {
  return apiFetch<ApiEmployee>("/employees", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function updateEmployee(
  employeeId: string,
  payload: Partial<{
    first_name: string;
    last_name: string;
    email: string;
    department_id: string | null;
    job_title: string | null;
    employment_status: "active" | "on_leave" | "terminated";
    is_active: boolean;
  }>,
): Promise<ApiEmployee> {
  return apiFetch<ApiEmployee>(`/employees/${employeeId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...getAuthHeaders() },
    body: JSON.stringify(payload),
  });
}

export async function deactivateEmployee(employeeId: string): Promise<void> {
  await apiFetch(`/employees/${employeeId}`, {
    method: "DELETE",
    headers: getAuthHeaders(),
  });
}
