import {
  Antenna,
  BrainCircuit,
  Cpu,
  Factory,
  House,
  Inbox,
  LibraryBig,
  ListChecks,
  PlugZap,
  MessageSquareText,
  ScanLine,
  Settings2,
  UsersRound,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  description: string;
  icon: LucideIcon;
  end?: boolean;
}

export interface NavSection {
  label: string;
  items: NavItem[];
}

export const NAV_SECTIONS: NavSection[] = [
  {
    label: "Workspace",
    items: [
      {
        to: "/",
        label: "Home",
        description: "Today's work, approvals and plant pulse.",
        icon: House,
        end: true,
      },
      {
        to: "/inbox",
        label: "Unified Inbox",
        description: "Every incoming signal in one operating queue.",
        icon: Inbox,
      },
      {
        to: "/production",
        label: "Production",
        description: "Lines, assets, output and anomalies.",
        icon: Factory,
      },
      {
        to: "/operations",
        label: "Operations",
        description: "Tasks, employees, departments and audit trail.",
        icon: ListChecks,
      },
    ],
  },
  {
    label: "Intelligence",
    items: [
      {
        to: "/copilot",
        label: "Industrial Copilot",
        description: "Ask grounded questions about the operation.",
        icon: ScanLine,
      },
      {
        to: "/ml",
        label: "ML Intelligence",
        description: "Data quality, anomalies, forecasts and model registry.",
        icon: Cpu,
      },
      {
        to: "/workforce",
        label: "AI Workforce",
        description: "Agent roster, capacity and governance.",
        icon: UsersRound,
      },
      {
        to: "/companion",
        label: "AI Companion",
        description: "A personal briefing across the workspace.",
        icon: MessageSquareText,
      },
    ],
  },
  {
    label: "Knowledge",
    items: [
      {
        to: "/memory",
        label: "Memory",
        description: "Verified facts, decisions and history used by AI.",
        icon: BrainCircuit,
      },
      {
        to: "/documents",
        label: "Documents",
        description: "Document library, versions and knowledge search.",
        icon: LibraryBig,
      },
    ],
  },
  {
    label: "System",
    items: [
      {
        to: "/canary",
        label: "Canary Historian",
        description: "Discover tags, map machines and monitor historian data.",
        icon: Antenna,
      },
      {
        to: "/connectors",
        label: "Connectors",
        description: "Integration catalogue, configuration and sync history.",
        icon: PlugZap,
      },
      {
        to: "/settings",
        label: "Settings",
        description: "Organization, access, connections and platform health.",
        icon: Settings2,
      },
    ],
  },
];

export const NAV_ITEMS = NAV_SECTIONS.flatMap((section) => section.items);

export function navItemForPath(pathname: string): NavItem | undefined {
  return NAV_ITEMS.find((item) =>
    item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(`${item.to}/`),
  );
}
