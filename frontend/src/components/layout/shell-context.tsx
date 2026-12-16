import { createContext, useContext } from "react";

import type { CompanionContextRef } from "@/lib/api/companion";

export interface WorkspaceOrganization {
  id: string;
  name: string;
  slug: string;
}

export type CompanionOpenContext = string | CompanionContextRef;

export interface ShellContextValue {
  organization: WorkspaceOrganization;
  organizations: WorkspaceOrganization[];
  setOrganization: (organization: WorkspaceOrganization) => void;
  openSearch: () => void;
  openNotifications: () => void;
  openCompanion: (context?: CompanionOpenContext) => void;
  closeCompanion: () => void;
}

export const ShellContext = createContext<ShellContextValue | null>(null);

export function useShell(): ShellContextValue {
  const context = useContext(ShellContext);
  if (!context) {
    throw new Error("useShell must be used inside AppShell");
  }
  return context;
}
