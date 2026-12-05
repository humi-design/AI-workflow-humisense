import { createContext, useContext } from "react";

export interface WorkspaceOrganization {
  id: string;
  name: string;
  site: string;
  plan: string;
}

export interface ShellContextValue {
  organization: WorkspaceOrganization;
  organizations: WorkspaceOrganization[];
  setOrganization: (organization: WorkspaceOrganization) => void;
  openSearch: () => void;
  openNotifications: () => void;
  openCompanion: (contextLabel?: string) => void;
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
