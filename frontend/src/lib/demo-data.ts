export type WorkItemStatus =
  | "new"
  | "triaged"
  | "in_progress"
  | "blocked"
  | "awaiting_approval"
  | "completed"
  | "rejected"
  | "cancelled";

export type WorkItemPriority = "low" | "normal" | "high" | "urgent";

export interface WorkItem {
  id: string;
  code: string;
  title: string;
  source: string;
  sourceLabel: string;
  category: string;
  status: WorkItemStatus;
  priority: WorkItemPriority;
  owner: string;
  ownerInitials: string;
  age: string;
  dueLabel: string;
  description: string;
  aiRecommendation?: string;
}

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "cancelled";

export interface Approval {
  id: string;
  code: string;
  title: string;
  requestedBy: string;
  taskCode: string;
  age: string;
  risk: "low" | "medium" | "high";
  summary: string;
  status: ApprovalStatus;
  expiresAt?: string | null;
}

export interface Alert {
  id: string;
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  time: string;
  source: string;
}

export interface Agent {
  id: string;
  name: string;
  role: string;
  model: string;
  status: "running" | "idle" | "attention";
  successRate: number;
  handled: number;
  lastRun: string;
  description: string;
}

export interface Machine {
  id: string;
  name: string;
  code: string;
  status: "running" | "idle" | "maintenance" | "offline" | "fault";
  utilization: number;
  lastService: string;
}

export interface ProductionLine {
  id: string;
  name: string;
  product: string;
  status: "active" | "maintenance" | "inactive";
  oee: number;
  output: number;
  target: number;
  machines: Machine[];
}

export interface Activity {
  id: string;
  actor: string;
  action: string;
  target: string;
  time: string;
  kind: "human" | "ai" | "system";
}

export interface Notification {
  id: string;
  title: string;
  detail: string;
  time: string;
  unread: boolean;
  href: string;
  kind: "approval" | "alert" | "mention" | "system";
}

export const demoOrganization = {
  id: "org_north_river",
  name: "North River Works",
  site: "North River Plant · Detroit",
  plan: "Enterprise",
};

export const demoOrganizations = [
  demoOrganization,
  { id: "org_gulf_coast", name: "Gulf Coast Polymers", site: "Baytown Plant · Texas", plan: "Enterprise" },
  { id: "org_helix", name: "Helix Components", site: "Brno Plant · Czechia", plan: "Growth" },
];

export const demoUser = {
  name: "Maya Chen",
  role: "Operations lead",
  initials: "MC",
  email: "maya.chen@northriver.example",
};

export const demoWorkItems: WorkItem[] = [
  {
    id: "wi_2481",
    code: "WI-2481",
    title: "Torque drift on Line 3 fastening station",
    source: "mqtt",
    sourceLabel: "Line 3 · MQTT",
    category: "Quality",
    status: "in_progress",
    priority: "urgent",
    owner: "J. Ortiz",
    ownerInitials: "JO",
    age: "18 min",
    dueLabel: "Today · 14:30",
    description:
      "Fastening station 3B has drifted 4.2% above the upper torque limit for the last 38 cycles. The trend started after the tool change at 09:12.",
    aiRecommendation:
      "Pause the station, verify tool calibration, and compare the last 50 readings against the maintenance log before releasing the batch.",
  },
  {
    id: "wi_2479",
    code: "WI-2479",
    title: "Supplier certificate missing for alloy batch A-1842",
    source: "email",
    sourceLabel: "Quality inbox",
    category: "Compliance",
    status: "awaiting_approval",
    priority: "high",
    owner: "R. Patel",
    ownerInitials: "RP",
    age: "42 min",
    dueLabel: "Today · 16:00",
    description:
      "The incoming material certificate for alloy batch A-1842 has not arrived. The batch is quarantined pending quality review.",
    aiRecommendation:
      "Hold the batch, send a document request to the supplier, and notify the quality lead. Do not release to production.",
  },
  {
    id: "wi_2476",
    code: "WI-2476",
    title: "Preventive maintenance window for Press 02",
    source: "erp",
    sourceLabel: "ERP · Work order",
    category: "Maintenance",
    status: "triaged",
    priority: "normal",
    owner: "S. Novak",
    ownerInitials: "SN",
    age: "1 hr",
    dueLabel: "Tomorrow · 08:00",
    description:
      "Scheduled 4-hour maintenance window for Press 02. Production planning has proposed a temporary shift to Press 04.",
    aiRecommendation:
      "Move two high-priority jobs to Press 04 and keep the maintenance window. No customer due dates are affected.",
  },
  {
    id: "wi_2471",
    code: "WI-2471",
    title: "Night shift handover notes need review",
    source: "teams",
    sourceLabel: "Teams · Handover",
    category: "Operations",
    status: "new",
    priority: "low",
    owner: "Unassigned",
    ownerInitials: "—",
    age: "2 hr",
    dueLabel: "Today · 17:00",
    description:
      "The night shift flagged three minor observations on the packaging line. None are blocking, but two need follow-up.",
    aiRecommendation:
      "Assign to the packaging line lead and merge duplicate observations before the afternoon handover.",
  },
  {
    id: "wi_2468",
    code: "WI-2468",
    title: "Energy spike on compressor bank C",
    source: "opcua",
    sourceLabel: "Utilities · OPC-UA",
    category: "Energy",
    status: "blocked",
    priority: "high",
    owner: "D. Mensah",
    ownerInitials: "DM",
    age: "3 hr",
    dueLabel: "Today · 15:15",
    description:
      "Compressor bank C is drawing 12% more power than its seven-day baseline. The maintenance team is waiting for a spare sensor.",
    aiRecommendation:
      "Run the bank at reduced load until the sensor is replaced. The expected energy cost avoids roughly €1,800 per day.",
  },
  {
    id: "wi_2462",
    code: "WI-2462",
    title: "Customer complaint: surface finish on batch 8841",
    source: "email",
    sourceLabel: "Customer care",
    category: "Customer",
    status: "completed",
    priority: "normal",
    owner: "A. Silva",
    ownerInitials: "AS",
    age: "Yesterday",
    dueLabel: "Closed",
    description:
      "Customer reported a surface finish deviation on batch 8841. Quality confirmed the root cause and the replacement batch shipped yesterday.",
    aiRecommendation: "No further action. Link the corrective action to the quality knowledge base.",
  },
];

export const demoApprovals: Approval[] = [
  {
    id: "ap_118",
    code: "AP-118",
    title: "Approve maintenance window for Press 02",
    requestedBy: "S. Novak",
    taskCode: "TSK-884",
    age: "12 min",
    risk: "medium",
    summary:
      "Four-hour maintenance window tomorrow at 08:00. Production moves two jobs to Press 04; no customer due dates change.",
    status: "pending",
  },
  {
    id: "ap_117",
    code: "AP-117",
    title: "Release quarantined alloy batch A-1842",
    requestedBy: "R. Patel",
    taskCode: "TSK-879",
    age: "38 min",
    risk: "high",
    summary:
      "Quality requests release of alloy batch A-1842 without the supplier certificate. This would bypass the incoming material hold.",
    status: "pending",
  },
  {
    id: "ap_115",
    code: "AP-115",
    title: "Adjust Line 3 speed target for the afternoon shift",
    requestedBy: "J. Ortiz",
    taskCode: "TSK-871",
    age: "1 hr",
    risk: "low",
    summary:
      "Reduce line speed by 4% for four hours while the torque trend is investigated. Output impact is approximately 60 units.",
    status: "pending",
  },
];

export const demoAlerts: Alert[] = [
  {
    id: "al_31",
    severity: "critical",
    title: "Line 3 torque trend is outside control limits",
    detail: "38 consecutive cycles above the upper limit. Batch release is paused.",
    time: "18 min ago",
    source: "Line 3 · Fastening 3B",
  },
  {
    id: "al_30",
    severity: "warning",
    title: "Compressor bank C energy use is 12% above baseline",
    detail: "The spare sensor is expected at 15:00. Reduced-load mode is active.",
    time: "3 hr ago",
    source: "Utilities · Compressor C",
  },
  {
    id: "al_28",
    severity: "info",
    title: "Night shift handover is ready for review",
    detail: "Three observations, two follow-ups, no blocking issues.",
    time: "5 hr ago",
    source: "Packaging line",
  },
];

export const demoAgents: Agent[] = [
  {
    id: "ag_triage",
    name: "Maintenance Triage",
    role: "Asset reliability",
    model: "GPT-4.1 mini",
    status: "running",
    successRate: 96,
    handled: 128,
    lastRun: "2 min ago",
    description: "Classifies asset signals, checks maintenance history, and drafts a triage plan.",
  },
  {
    id: "ag_quality",
    name: "Quality Sentinel",
    role: "Quality assurance",
    model: "Claude Sonnet",
    status: "attention",
    successRate: 91,
    handled: 84,
    lastRun: "18 min ago",
    description: "Watches control limits and prepares containment notes for quality review.",
  },
  {
    id: "ag_supply",
    name: "Supply Follow-up",
    role: "Procurement",
    model: "Groq Llama 3.3",
    status: "idle",
    successRate: 94,
    handled: 211,
    lastRun: "1 hr ago",
    description: "Chases missing documents and summarizes supplier responses for buyers.",
  },
  {
    id: "ag_handover",
    name: "Shift Handover",
    role: "Operations",
    model: "GPT-4.1 mini",
    status: "idle",
    successRate: 98,
    handled: 64,
    lastRun: "5 hr ago",
    description: "Turns shift notes into a structured handover with owners and follow-ups.",
  },
];

export const demoProductionLines: ProductionLine[] = [
  {
    id: "line_01",
    name: "Line 01",
    product: "Alloy housing · A-series",
    status: "active",
    oee: 88,
    output: 1_240,
    target: 1_400,
    machines: [
      { id: "m_101", name: "Press 01", code: "PR-101", status: "running", utilization: 92, lastService: "12 days ago" },
      { id: "m_102", name: "Press 02", code: "PR-102", status: "maintenance", utilization: 0, lastService: "Today" },
      { id: "m_103", name: "CNC 01", code: "CN-103", status: "running", utilization: 86, lastService: "24 days ago" },
    ],
  },
  {
    id: "line_03",
    name: "Line 03",
    product: "Precision bracket · B-series",
    status: "active",
    oee: 81,
    output: 980,
    target: 1_200,
    machines: [
      { id: "m_301", name: "Fastening 3A", code: "FS-301", status: "running", utilization: 78, lastService: "8 days ago" },
      { id: "m_302", name: "Fastening 3B", code: "FS-302", status: "fault", utilization: 34, lastService: "41 days ago" },
      { id: "m_303", name: "Vision 3C", code: "VS-303", status: "running", utilization: 81, lastService: "19 days ago" },
    ],
  },
  {
    id: "line_05",
    name: "Line 05",
    product: "Sealed actuator · C-series",
    status: "active",
    oee: 84,
    output: 1_105,
    target: 1_300,
    machines: [
      { id: "m_501", name: "Assembly 5A", code: "AS-501", status: "running", utilization: 88, lastService: "15 days ago" },
      { id: "m_502", name: "Leak test 5B", code: "LT-502", status: "running", utilization: 72, lastService: "30 days ago" },
      { id: "m_503", name: "Packaging 5C", code: "PK-503", status: "idle", utilization: 18, lastService: "6 days ago" },
    ],
  },
];

export const demoActivities: Activity[] = [
  {
    id: "ac_1",
    actor: "Quality Sentinel",
    action: "flagged a control-limit breach",
    target: "WI-2481",
    time: "18 min ago",
    kind: "ai",
  },
  {
    id: "ac_2",
    actor: "Maya Chen",
    action: "moved a work item to review",
    target: "WI-2479",
    time: "42 min ago",
    kind: "human",
  },
  {
    id: "ac_3",
    actor: "Maintenance Triage",
    action: "drafted a containment plan",
    target: "Line 3",
    time: "1 hr ago",
    kind: "ai",
  },
  {
    id: "ac_4",
    actor: "System",
    action: "ingested 1,284 telemetry readings",
    target: "OPC-UA gateway",
    time: "2 hr ago",
    kind: "system",
  },
  {
    id: "ac_5",
    actor: "R. Patel",
    action: "requested approval",
    target: "AP-117",
    time: "38 min ago",
    kind: "human",
  },
];

export const demoNotifications: Notification[] = [
  {
    id: "nt_1",
    title: "Approval required · AP-118",
    detail: "Press 02 maintenance window is waiting for your decision.",
    time: "12 min ago",
    unread: true,
    href: "/inbox?approval=ap_118",
    kind: "approval",
  },
  {
    id: "nt_2",
    title: "Critical alert · Line 3",
    detail: "Torque drift is outside control limits on Fastening 3B.",
    time: "18 min ago",
    unread: true,
    href: "/production",
    kind: "alert",
  },
  {
    id: "nt_3",
    title: "Quality Sentinel mentioned you",
    detail: "Review the containment note for batch A-1842.",
    time: "38 min ago",
    unread: true,
    href: "/inbox?work=wi_2479",
    kind: "mention",
  },
  {
    id: "nt_4",
    title: "Night shift handover is ready",
    detail: "Three observations were added to the operations queue.",
    time: "5 hr ago",
    unread: false,
    href: "/inbox?work=wi_2471",
    kind: "system",
  },
];

export const demoTasks = [
  { id: "tsk_884", code: "TSK-884", title: "Plan Press 02 maintenance window", status: "awaiting_approval", owner: "S. Novak", progress: 72 },
  { id: "tsk_879", code: "TSK-879", title: "Resolve alloy batch A-1842 hold", status: "ai_working", owner: "Quality Sentinel", progress: 48 },
  { id: "tsk_871", code: "TSK-871", title: "Stabilize Line 3 torque trend", status: "in_progress", owner: "J. Ortiz", progress: 64 },
];

export const copilotPrompts = [
  "Summarize the Line 3 torque issue and the safest next step.",
  "Which open work items are at risk of missing their due time?",
  "Draft a shift handover for the afternoon supervisor.",
  "Compare compressor bank C against its seven-day baseline.",
];

export const companionPrompts = [
  "What needs my attention before the afternoon shift?",
  "Prepare a two-minute briefing on Line 3.",
  "Find the approval that carries the highest operational risk.",
  "What changed since my last login?",
];

export const companionReplies: Record<string, string> = {
  default:
    "I can see the North River workspace. The highest-priority item is the Line 3 torque drift: 38 cycles above the control limit, with batch release paused. I would verify tool calibration first, then review the last 50 readings before releasing the batch.",
  line3:
    "Line 3 is running at 81% OEE with Fastening 3B in a fault state. The torque trend moved above the upper limit after the 09:12 tool change. The safest next step is to keep the station paused, confirm calibration, and compare the last 50 readings with the maintenance log.",
  approval:
    "The highest-risk approval is AP-117: releasing alloy batch A-1842 without the supplier certificate. It bypasses the incoming material hold. AP-118 is lower risk and can be handled with a production rebalance.",
  shift:
    "Before the afternoon shift: confirm the Line 3 containment plan, decide AP-118, check the compressor C spare sensor ETA, and assign the two packaging follow-ups from the night handover.",
};
