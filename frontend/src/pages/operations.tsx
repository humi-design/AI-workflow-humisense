import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  Download,
  MessageSquare,
  Plus,
  ShieldCheck,
  UserRound,
  UsersRound,
} from "lucide-react";
import { useState } from "react";

import { AlertsPanel, RetentionPanel } from "@/components/operations/governance-panels";
import { DataTable, type DataTableColumn } from "@/components/shell/data-table";
import { Dialog, SlideOver } from "@/components/shell/dialog";
import { FilterSelect, SearchField } from "@/components/shell/filter-bar";
import { PageHeader } from "@/components/shell/page-header";
import { KeyValue, MetricStrip, Panel, PriorityLabel, SectionHeading, StatusLabel } from "@/components/shell/presentation";
import { EmptyState, ErrorState, LoadingState } from "@/components/shell/states";
import { Button } from "@/components/ui/button";
import {
  archiveDepartment,
  createDepartment,
  createEmployee,
  fetchDepartments,
  fetchEmployees,
  updateDepartment,
  updateEmployee,
  type ApiDepartment,
  type ApiEmployee,
} from "@/lib/api/people";
import {
  addTaskComment,
  createTask,
  downloadAuditExport,
  fetchAuditEvents,
  fetchTaskComments,
  fetchTasks,
  transitionTask,
  updateTask,
  verifyAuditChain,
  type ApiAuditEvent,
  type ApiTask,
  type ApiTaskStatus,
} from "@/lib/api/work";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

type Tab = "tasks" | "people" | "departments" | "audit" | "retention" | "alerts";

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "tasks", label: "Tasks" },
  { id: "people", label: "Employees" },
  { id: "departments", label: "Departments" },
  { id: "audit", label: "Audit trail" },
  { id: "retention", label: "Retention" },
  { id: "alerts", label: "Alerts" },
];

const TASK_GROUPS: Array<{ label: string; statuses: ApiTaskStatus[] }> = [
  { label: "Open", statuses: ["new", "classified", "assigned", "ai_working", "ai_partially_completed", "employee_required"] },
  { label: "Awaiting approval", statuses: ["awaiting_approval"] },
  { label: "Approved", statuses: ["approved", "executing"] },
  { label: "Closed", statuses: ["completed", "rejected", "failed", "cancelled"] },
];

const TRANSITIONS: Partial<Record<ApiTaskStatus, ApiTaskStatus[]>> = {
  new: ["classified", "cancelled"],
  classified: ["assigned", "cancelled"],
  assigned: ["ai_working", "employee_required", "awaiting_approval", "cancelled"],
  ai_working: ["ai_completed", "ai_partially_completed", "failed", "cancelled"],
  ai_partially_completed: ["employee_required", "awaiting_approval", "completed", "cancelled"],
  ai_completed: ["awaiting_approval", "completed", "cancelled"],
  employee_required: ["assigned", "awaiting_approval", "executing", "completed", "cancelled"],
  awaiting_approval: ["approved", "rejected", "cancelled"],
  approved: ["executing", "completed", "cancelled"],
  executing: ["completed", "failed", "cancelled"],
};

function CreateTaskDialog({ open, onClose, employees, onSaved }: { open: boolean; onClose: () => void; employees: ApiEmployee[]; onSaved: () => void }) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("normal");
  const [employeeId, setEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => createTask({ title, description: description || undefined, priority, assigned_employee_id: employeeId || undefined }),
    onSuccess: () => { onSaved(); onClose(); setTitle(""); setDescription(""); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Task could not be created."),
  });
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onClose(); }} title="Create task" description="Tasks are tenant scoped and can be assigned to an employee." footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => mutation.mutate()} disabled={!title.trim() || mutation.isPending}>Create task</Button></>}>
      <div className="space-y-4">
        {error ? <ErrorState title="Not created" description={error} /> : null}
        <label className="block"><span className="eyebrow text-muted-foreground">Title *</span><input value={title} onChange={(event) => setTitle(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Description</span><textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={3} className="mt-2 w-full border bg-background px-3 py-2 text-sm" /></label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="eyebrow text-muted-foreground">Priority</span><select value={priority} onChange={(event) => setPriority(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">{["low", "normal", "high", "urgent"].map((item) => <option key={item}>{item}</option>)}</select></label>
          <label className="block"><span className="eyebrow text-muted-foreground">Assignee</span><select value={employeeId} onChange={(event) => setEmployeeId(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm"><option value="">Unassigned</option>{employees.map((employee) => <option key={employee.id} value={employee.id}>{employee.first_name} {employee.last_name}</option>)}</select></label>
        </div>
      </div>
    </Dialog>
  );
}

function TaskDetail({ task, employees, onClose, onChanged }: { task: ApiTask | null; employees: ApiEmployee[]; onClose: () => void; onChanged: () => void }) {
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const commentsQuery = useQuery({ queryKey: ["task-comments", task?.id], queryFn: () => fetchTaskComments(task!.id), enabled: Boolean(task) });
  const auditQuery = useQuery({ queryKey: ["task-audit", task?.id], queryFn: () => fetchAuditEvents({ entityType: "task", entityId: task!.id, limit: 30 }), enabled: Boolean(task) });
  const transitionMutation = useMutation({
    mutationFn: (status: ApiTaskStatus) => transitionTask(task!.id, status),
    onSuccess: () => { onChanged(); void auditQuery.refetch(); setError(null); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Transition failed."),
  });
  const assignMutation = useMutation({
    mutationFn: (employeeId: string) => updateTask(task!.id, { assigned_employee_id: employeeId || null }),
    onSuccess: () => { onChanged(); void auditQuery.refetch(); setError(null); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Assignment failed."),
  });
  const commentMutation = useMutation({
    mutationFn: () => addTaskComment(task!.id, comment),
    onSuccess: () => { setComment(""); void commentsQuery.refetch(); void auditQuery.refetch(); onChanged(); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Comment failed."),
  });
  if (!task) return null;
  const next = TRANSITIONS[task.status] ?? [];
  return (
    <SlideOver open onClose={onClose} title={task.title} description={`${task.status.replaceAll("_", " ")} · ${task.priority} priority`} width="max-w-2xl">
      <div className="space-y-5 p-5">
        {error ? <ErrorState title="Action failed" description={error} /> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <KeyValue label="Status"><StatusLabel status={task.status} /></KeyValue>
          <KeyValue label="Priority"><PriorityLabel priority={task.priority} /></KeyValue>
          <KeyValue label="Due">{task.due_at ? formatDate(task.due_at) : "No due date"}</KeyValue>
          <KeyValue label="Created">{formatDate(task.created_at)}</KeyValue>
        </div>
        <p className="text-sm leading-6 text-muted-foreground">{task.description ?? "No description."}</p>
        <div>
          <p className="eyebrow text-muted-foreground">Assignee</p>
          <select value={task.assigned_employee_id ?? ""} onChange={(event) => assignMutation.mutate(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm">
            <option value="">Unassigned</option>
            {employees.map((employee) => <option key={employee.id} value={employee.id}>{employee.first_name} {employee.last_name}</option>)}
          </select>
        </div>
        {next.length > 0 ? (
          <div>
            <p className="eyebrow text-muted-foreground">Move task</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {next.map((status) => <Button key={status} size="sm" variant="outline" onClick={() => transitionMutation.mutate(status)} disabled={transitionMutation.isPending}>{status.replaceAll("_", " ")}</Button>)}
            </div>
          </div>
        ) : null}
        <div className="border-t pt-4">
          <SectionHeading title="Comments" description="Comments are recorded in the audit trail." action={<MessageSquare className="size-4 text-muted-foreground" aria-hidden="true" />} />
          <div className="mt-3 space-y-2">
            {commentsQuery.isLoading ? <LoadingState rows={2} /> : null}
            {commentsQuery.data?.map((item) => <div key={item.id} className="border px-3 py-2"><p className="text-sm">{item.body}</p><p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">{formatRelative(item.created_at)}</p></div>)}
            {commentsQuery.data?.length === 0 ? <p className="text-xs text-muted-foreground">No comments yet.</p> : null}
          </div>
          <div className="mt-3 flex gap-2">
            <input value={comment} onChange={(event) => setComment(event.target.value)} placeholder="Add a comment" className="h-9 min-w-0 flex-1 border bg-background px-3 text-sm" />
            <Button size="sm" onClick={() => commentMutation.mutate()} disabled={!comment.trim() || commentMutation.isPending}>Post</Button>
          </div>
        </div>
        <div className="border-t pt-4">
          <SectionHeading title="Activity" description="Audit events for this task." action={<ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />} />
          <div className="mt-3 space-y-2">
            {auditQuery.data?.map((event) => <div key={event.id} className="flex items-center justify-between gap-3 text-xs"><span>{event.action}</span><span className="font-mono text-[9px] text-muted-foreground">{formatRelative(event.occurred_at)}</span></div>)}
            {auditQuery.data?.length === 0 ? <p className="text-xs text-muted-foreground">No audit events yet.</p> : null}
          </div>
        </div>
      </div>
    </SlideOver>
  );
}

function CreateDepartmentDialog({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => createDepartment({ name, code, description: description || undefined }),
    onSuccess: () => { onSaved(); onClose(); setName(""); setCode(""); setDescription(""); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Department could not be created."),
  });
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onClose(); }} title="Create department" footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => mutation.mutate()} disabled={!name.trim() || !code.trim() || mutation.isPending}>Create</Button></>}>
      <div className="space-y-4">
        {error ? <ErrorState title="Not created" description={error} /> : null}
        <label className="block"><span className="eyebrow text-muted-foreground">Name *</span><input value={name} onChange={(event) => setName(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Code *</span><input value={code} onChange={(event) => setCode(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <label className="block"><span className="eyebrow text-muted-foreground">Description</span><textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={2} className="mt-2 w-full border bg-background px-3 py-2 text-sm" /></label>
      </div>
    </Dialog>
  );
}

function CreateEmployeeDialog({ open, onClose, departments, onSaved }: { open: boolean; onClose: () => void; departments: ApiDepartment[]; onSaved: () => void }) {
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [email, setEmail] = useState("");
  const [number, setNumber] = useState(() => `EMP-${Date.now().toString().slice(-5)}`);
  const [departmentId, setDepartmentId] = useState("");
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => createEmployee({ employee_number: number, first_name: first, last_name: last, email, department_id: departmentId || undefined, job_title: title || undefined }),
    onSuccess: () => { onSaved(); onClose(); setFirst(""); setLast(""); setEmail(""); setTitle(""); },
    onError: (mutationError) => setError(mutationError instanceof Error ? mutationError.message : "Employee could not be created."),
  });
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onClose(); }} title="Create employee" description="This creates the employee record. Invite a user separately through Members & access." footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={() => mutation.mutate()} disabled={!first || !last || !email || mutation.isPending}>Create employee</Button></>}>
      <div className="space-y-4">
        {error ? <ErrorState title="Not created" description={error} /> : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="eyebrow text-muted-foreground">First name *</span><input value={first} onChange={(event) => setFirst(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
          <label className="block"><span className="eyebrow text-muted-foreground">Last name *</span><input value={last} onChange={(event) => setLast(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        </div>
        <label className="block"><span className="eyebrow text-muted-foreground">Email *</span><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block"><span className="eyebrow text-muted-foreground">Employee number</span><input value={number} onChange={(event) => setNumber(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
          <label className="block"><span className="eyebrow text-muted-foreground">Department</span><select value={departmentId} onChange={(event) => setDepartmentId(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm"><option value="">Unassigned</option>{departments.map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}</select></label>
        </div>
        <label className="block"><span className="eyebrow text-muted-foreground">Job title</span><input value={title} onChange={(event) => setTitle(event.target.value)} className="mt-2 h-10 w-full border bg-background px-3 text-sm" /></label>
      </div>
    </Dialog>
  );
}

export function OperationsPage() {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("tasks");
  const [taskFilter, setTaskFilter] = useState("");
  const [taskQuery, setTaskQuery] = useState("");
  const [selectedTask, setSelectedTask] = useState<ApiTask | null>(null);
  const [createTaskOpen, setCreateTaskOpen] = useState(false);
  const [createDepartmentOpen, setCreateDepartmentOpen] = useState(false);
  const [createEmployeeOpen, setCreateEmployeeOpen] = useState(false);
  const [peopleQuery, setPeopleQuery] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [auditAction, setAuditAction] = useState("");

  const tasksQuery = useQuery({ queryKey: ["tasks", taskFilter], queryFn: () => fetchTasks({ status: taskFilter || undefined }) });
  const employeesQuery = useQuery({ queryKey: ["employees", peopleQuery, departmentFilter], queryFn: () => fetchEmployees({ q: peopleQuery || undefined, departmentId: departmentFilter || undefined }) });
  const departmentsQuery = useQuery({ queryKey: ["departments"], queryFn: () => fetchDepartments() });
  const auditQuery = useQuery({ queryKey: ["audit", auditAction], queryFn: () => fetchAuditEvents({ limit: 200 }) });

  const verifyAudit = useMutation({ mutationFn: verifyAuditChain });
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    void queryClient.invalidateQueries({ queryKey: ["employees"] });
    void queryClient.invalidateQueries({ queryKey: ["departments"] });
    void queryClient.invalidateQueries({ queryKey: ["audit"] });
  };
  const employeeAction = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) => active ? updateEmployee(id, { is_active: false, employment_status: "terminated" }) : updateEmployee(id, { is_active: true, employment_status: "active" }),
    onSuccess: invalidate,
  });
  const departmentArchive = useMutation({ mutationFn: archiveDepartment, onSuccess: invalidate });

  const tasks = (tasksQuery.data ?? []).filter((task) => task.title.toLowerCase().includes(taskQuery.toLowerCase()));
  const employees = employeesQuery.data ?? [];
  const departments = departmentsQuery.data ?? [];
  const departmentName = (id: string | null) => departments.find((department) => department.id === id)?.name ?? "Unassigned";
  const employeeName = (id: string | null) => {
    const employee = employees.find((item) => item.id === id);
    return employee ? `${employee.first_name} ${employee.last_name}` : "Unassigned";
  };
  const activeTasks = tasks.filter((task) => !["completed", "rejected", "failed", "cancelled"].includes(task.status)).length;
  const audit = (auditQuery.data ?? []).filter((event) => event.action.includes(auditAction));
  const employeeColumns: DataTableColumn<ApiEmployee>[] = [
    { key: "name", header: "Employee", render: (employee) => <div><p className="text-sm font-medium">{employee.first_name} {employee.last_name}</p><p className="text-[11px] text-muted-foreground">{employee.email}</p></div> },
    { key: "number", header: "Number", render: (employee) => <span className="font-mono text-[10px]">{employee.employee_number}</span> },
    { key: "department", header: "Department", render: (employee) => departmentName(employee.department_id) },
    { key: "title", header: "Job title", render: (employee) => employee.job_title ?? "—" },
    { key: "status", header: "Status", render: (employee) => <StatusLabel status={employee.is_active ? employee.employment_status : "inactive"} /> },
    { key: "actions", header: "Actions", render: (employee) => <Button size="sm" variant="ghost" onClick={() => employeeAction.mutate({ id: employee.id, active: employee.is_active })}>{employee.is_active ? "Deactivate" : "Reactivate"}</Button> },
  
  ];
  const auditColumns: DataTableColumn<ApiAuditEvent>[] = [
    { key: "action", header: "Action", render: (event) => <span className="font-mono text-[10px]">{event.action}</span> },
    { key: "entity", header: "Resource", render: (event) => <span className="text-xs">{event.entity_type}{event.entity_id ? ` · ${event.entity_id.slice(0, 8)}` : ""}</span> },
    { key: "actor", header: "Actor", render: (event) => <span className="text-xs">{event.actor_type}{event.actor_user_id ? ` · ${event.actor_user_id.slice(0, 8)}` : ""}</span> },
    { key: "request", header: "Request", render: (event) => <span className="font-mono text-[9px] text-muted-foreground">{event.request_id?.slice(0, 12) ?? "—"}</span> },
    { key: "occurred", header: "Occurred", render: (event) => <span className="font-mono text-[10px]">{formatDate(event.occurred_at)}</span> },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operations / People & work"
        title="Operations"
        description="Tasks, assignments, comments, departments, employees and the audit trail in one operating surface."
        actions={<><Button variant="outline" onClick={() => setCreateEmployeeOpen(true)}><UserRound aria-hidden="true" />Add employee</Button><Button onClick={() => setCreateTaskOpen(true)}><Plus aria-hidden="true" />Create task</Button></>}
      />
      <MetricStrip metrics={[
        { label: "Open tasks", value: String(activeTasks), detail: `${tasks.length} in current view`, tone: activeTasks > 0 ? "warning" : "ok" },
        { label: "Employees", value: String(employees.length), detail: `${employees.filter((employee) => employee.is_active).length} active`, tone: "ok" },
        { label: "Departments", value: String(departments.length), detail: "Organization scoped", tone: "ok" },
        { label: "Audit events", value: String(auditQuery.data?.length ?? 0), detail: "Tenant trail", tone: "ok" },
      ]} />
      <div className="flex flex-wrap gap-1 border-b">
        {TABS.map((item) => <button key={item.id} type="button" onClick={() => setTab(item.id)} className={cn("border-b-2 px-4 py-2.5 text-sm", tab === item.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground")}>{item.label}</button>)}
      </div>

      {tab === "tasks" ? (
        <div className="space-y-4">
          <Panel>
            <div className="flex flex-col gap-3 border-b px-4 py-4 lg:flex-row lg:items-center lg:justify-between">
              <SectionHeading title="Task board" description="Status, priority, assignee and source of every operational task." />
              <div className="flex flex-wrap gap-2">
                <SearchField value={taskQuery} onChange={setTaskQuery} placeholder="Search tasks" />
                <FilterSelect value={taskFilter} onChange={setTaskFilter} label="Filter by task status" options={[{ value: "", label: "All statuses" }, ...Array.from(new Set(tasks.map((task) => task.status))).map((status) => ({ value: status, label: status.replaceAll("_", " ") }))]} />
              </div>
            </div>
            {tasksQuery.isLoading ? <LoadingState rows={4} /> : null}
            {tasksQuery.isError ? <ErrorState title="Tasks unavailable" description={tasksQuery.error instanceof Error ? tasksQuery.error.message : undefined} onRetry={() => void tasksQuery.refetch()} /> : null}
            <div className="grid gap-3 p-4 lg:grid-cols-4">
              {TASK_GROUPS.map((group) => {
                const groupTasks = tasks.filter((task) => group.statuses.includes(task.status));
                return (
                  <div key={group.label} className="border bg-muted/20">
                    <div className="border-b px-3 py-2"><p className="font-mono text-[9px] uppercase tracking-[0.12em] text-muted-foreground">{group.label} · {groupTasks.length}</p></div>
                    <div className="space-y-2 p-2">
                      {groupTasks.map((task) => (
                        <button key={task.id} type="button" onClick={() => setSelectedTask(task)} className="w-full border bg-card p-3 text-left transition-colors hover:border-primary/50">
                          <p className="text-sm font-medium leading-5">{task.title}</p>
                          <div className="mt-2 flex flex-wrap items-center gap-2"><StatusLabel status={task.status} /><PriorityLabel priority={task.priority} /></div>
                          <p className="mt-2 text-[11px] text-muted-foreground">{employeeName(task.assigned_employee_id)} · {task.due_at ? formatDate(task.due_at) : "no due date"}</p>
                        </button>
                      ))}
                      {groupTasks.length === 0 ? <p className="px-2 py-4 text-xs text-muted-foreground">No tasks.</p> : null}
                    </div>
                  </div>
                );
              })}
            </div>
          </Panel>
        </div>
      ) : null}

      {tab === "people" ? (
        <Panel>
          <div className="flex flex-col gap-3 border-b px-4 py-4 lg:flex-row lg:items-center lg:justify-between">
            <SectionHeading title="Employees" description="People, departments, assignments and employment status." />
            <div className="flex flex-wrap gap-2"><SearchField value={peopleQuery} onChange={setPeopleQuery} placeholder="Search people" /><FilterSelect value={departmentFilter} onChange={setDepartmentFilter} label="Filter by department" options={[{ value: "", label: "All departments" }, ...departments.map((department) => ({ value: department.id, label: department.name }))]} /></div>
          </div>
          <DataTable columns={employeeColumns} rows={employees} getRowKey={(employee) => employee.id} isLoading={employeesQuery.isLoading} error={employeesQuery.error instanceof Error ? employeesQuery.error.message : null} onRetry={() => void employeesQuery.refetch()} emptyTitle="No employees" emptyDescription="Add an employee to assign work." />
        </Panel>
      ) : null}

      {tab === "departments" ? (
        <div className="space-y-4">
          <div className="flex justify-end"><Button onClick={() => setCreateDepartmentOpen(true)}><Plus aria-hidden="true" />Create department</Button></div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {departments.map((department) => (
              <Panel key={department.id}>
                <div className="border-b px-4 py-3"><p className="text-sm font-semibold">{department.name}</p><p className="mt-1 font-mono text-[9px] uppercase tracking-[0.1em] text-muted-foreground">{department.code}</p></div>
                <div className="p-4">
                  <p className="text-xs leading-5 text-muted-foreground">{department.description ?? "No description."}</p>
                  <p className="mt-3 text-xs">{employees.filter((employee) => employee.department_id === department.id).length} members</p>
                  <div className="mt-3 flex gap-2"><Button size="sm" variant="ghost" onClick={() => updateDepartment(department.id, { is_active: !department.is_active })}>{department.is_active ? "Disable" : "Enable"}</Button><Button size="sm" variant="ghost" onClick={() => departmentArchive.mutate(department.id)}><Archive aria-hidden="true" />Archive</Button></div>
                </div>
              </Panel>
            ))}
          </div>
          {departments.length === 0 ? <EmptyState title="No departments" description="Create the first department." icon={UsersRound} /> : null}
        </div>
      ) : null}

      {tab === "retention" ? <RetentionPanel /> : null}
      {tab === "alerts" ? <AlertsPanel /> : null}

      {tab === "audit" ? (
        <Panel>
          <div className="flex flex-col gap-3 border-b px-4 py-4 lg:flex-row lg:items-center lg:justify-between">
            <SectionHeading title="Audit trail" description="Tenant-scoped events. Exports carry a SHA-256 manifest." action={<ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />} />
            <div className="flex flex-wrap gap-2"><SearchField value={auditAction} onChange={setAuditAction} placeholder="Filter action" /><Button variant="outline" onClick={() => verifyAudit.mutate()} disabled={verifyAudit.isPending}><ShieldCheck aria-hidden="true" />Verify chain</Button><Button variant="outline" onClick={() => void downloadAuditExport("csv")}><Download aria-hidden="true" />CSV</Button><Button variant="outline" onClick={() => void downloadAuditExport("json")}><Download aria-hidden="true" />JSON</Button></div>
          </div>
          {verifyAudit.data ? (
            <div className={verifyAudit.data.valid ? "border-b bg-success/10 px-4 py-3 text-xs text-success" : "border-b bg-destructive/10 px-4 py-3 text-xs text-destructive"}>
              {verifyAudit.data.valid
                ? `Audit chain verified across ${verifyAudit.data.checked} events.`
                : `Audit chain failed at event ${verifyAudit.data.broken_event_id ?? "unknown"} (${verifyAudit.data.reason ?? "mismatch"}).`}
            </div>
          ) : null}
          {verifyAudit.isError ? (
            <div className="border-b bg-destructive/10 px-4 py-3 text-xs text-destructive">
              {verifyAudit.error instanceof Error ? verifyAudit.error.message : "Audit chain could not be verified."}
            </div>
          ) : null}
          <DataTable columns={auditColumns} rows={audit} getRowKey={(event) => event.id} isLoading={auditQuery.isLoading} error={auditQuery.error instanceof Error ? auditQuery.error.message : null} onRetry={() => void auditQuery.refetch()} emptyTitle="No audit events" emptyDescription="Security and business events will appear here." />
        </Panel>
      ) : null}

      <CreateTaskDialog open={createTaskOpen} onClose={() => setCreateTaskOpen(false)} employees={employees} onSaved={invalidate} />
      <CreateDepartmentDialog open={createDepartmentOpen} onClose={() => setCreateDepartmentOpen(false)} onSaved={invalidate} />
      <CreateEmployeeDialog open={createEmployeeOpen} onClose={() => setCreateEmployeeOpen(false)} departments={departments} onSaved={invalidate} />
      {selectedTask ? <TaskDetail task={selectedTask} employees={employees} onClose={() => setSelectedTask(null)} onChanged={() => { invalidate(); void tasksQuery.refetch(); }} /> : null}
    </div>
  );
}
