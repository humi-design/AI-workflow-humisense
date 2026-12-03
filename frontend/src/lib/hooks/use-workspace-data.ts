import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  demoApprovals,
  demoNotifications,
  demoProductionLines,
  demoWorkItems,
  type Alert,
  type Approval,
  type Notification,
  type ProductionLine,
  type WorkItem,
  type WorkItemPriority,
} from "@/lib/demo-data";
import {
  createWorkItem,
  fetchApprovals,
  fetchAnomalies,
  fetchMachines,
  fetchNotifications,
  fetchProductionLines,
  fetchWorkItems,
  mapAnomaly,
  mapApproval,
  mapNotification,
  mapProductionLine,
  mapWorkItem,
} from "@/lib/api/domain";
import { getAccessToken } from "@/lib/api/session";

export type DataSource = "demo" | "live" | "demo-fallback";

interface WorkspaceData<T> {
  data: T;
  source: DataSource;
  isLoading: boolean;
  error: string | null;
  refetch: () => void;
}

function errorMessage(error: unknown): string | null {
  if (!error) return null;
  return error instanceof Error ? error.message : "The live API is unavailable.";
}

export function useWorkItems(): WorkspaceData<WorkItem[]> {
  const token = getAccessToken();
  const query = useQuery({
    queryKey: ["work-items", token],
    queryFn: fetchWorkItems,
    enabled: Boolean(token),
    retry: false,
  });

  if (!token) {
    return {
      data: demoWorkItems,
      source: "demo",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ? query.data.map(mapWorkItem) : demoWorkItems,
    source: query.data ? "live" : query.isLoading ? "demo" : "demo-fallback",
    isLoading: query.isLoading,
    error: errorMessage(query.error),
    refetch: () => void query.refetch(),
  };
}

export function useApprovals(): WorkspaceData<Approval[]> {
  const token = getAccessToken();
  const query = useQuery({
    queryKey: ["approvals", token],
    queryFn: fetchApprovals,
    enabled: Boolean(token),
    retry: false,
  });

  if (!token) {
    return {
      data: demoApprovals,
      source: "demo",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ? query.data.map(mapApproval) : demoApprovals,
    source: query.data ? "live" : query.isLoading ? "demo" : "demo-fallback",
    isLoading: query.isLoading,
    error: errorMessage(query.error),
    refetch: () => void query.refetch(),
  };
}

export function useNotifications(): WorkspaceData<Notification[]> {
  const token = getAccessToken();
  const query = useQuery({
    queryKey: ["notifications", token],
    queryFn: fetchNotifications,
    enabled: Boolean(token),
    retry: false,
  });

  if (!token) {
    return {
      data: demoNotifications,
      source: "demo",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ? query.data.map(mapNotification) : demoNotifications,
    source: query.data ? "live" : query.isLoading ? "demo" : "demo-fallback",
    isLoading: query.isLoading,
    error: errorMessage(query.error),
    refetch: () => void query.refetch(),
  };
}

export function useProduction(): WorkspaceData<{
  lines: ProductionLine[];
  anomalies: Alert[];
}> {
  const token = getAccessToken();
  const query = useQuery({
    queryKey: ["production", token],
    queryFn: async () => {
      const [lines, machines, anomalies] = await Promise.all([
        fetchProductionLines(),
        fetchMachines(),
        fetchAnomalies(),
      ]);
      return {
        lines: lines.map((line) => mapProductionLine(line, machines)),
        anomalies: anomalies.map(mapAnomaly),
      };
    },
    enabled: Boolean(token),
    retry: false,
  });

  if (!token) {
    return {
      data: { lines: demoProductionLines, anomalies: [] },
      source: "demo",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ?? { lines: demoProductionLines, anomalies: [] },
    source: query.data ? "live" : query.isLoading ? "demo" : "demo-fallback",
    isLoading: query.isLoading,
    error: errorMessage(query.error),
    refetch: () => void query.refetch(),
  };
}

export function useCreateWorkItem() {
  const queryClient = useQueryClient();
  const token = getAccessToken();

  return useMutation({
    mutationFn: async (input: {
      title: string;
      description?: string;
      priority: WorkItemPriority;
      category?: string;
    }): Promise<WorkItem> => {
      if (!token) {
        const id = `local_${Date.now()}`;
        return {
          id,
          code: `WI-${id.slice(-4).toUpperCase()}`,
          title: input.title,
          source: "manual",
          sourceLabel: "Manual entry",
          category: input.category ?? "Operations",
          status: "new",
          priority: input.priority,
          owner: "Unassigned",
          ownerInitials: "—",
          age: "just now",
          dueLabel: "No due date",
          description: input.description ?? "Created from the unified inbox.",
        };
      }

      const created = await createWorkItem({
        source: "manual",
        source_record_id: `manual-${Date.now()}`,
        title: input.title,
        description: input.description,
        priority: input.priority,
        category: input.category,
      });
      return mapWorkItem(created);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["work-items"] });
    },
  });
}
