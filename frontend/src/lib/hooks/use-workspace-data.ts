import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type {
  Alert,
  Approval,
  Notification,
  ProductionLine,
  WorkItem,
  WorkItemPriority,
} from "@/lib/domain-types";
import {
  createWorkItem,
  decideApproval,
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

export type DataSource = "live" | "offline";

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
      data: [],
      source: "offline",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ? query.data.map(mapWorkItem) : [],
    source: "live",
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
      data: [],
      source: "offline",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ? query.data.map(mapApproval) : [],
    source: "live",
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
      data: [],
      source: "offline",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ? query.data.map(mapNotification) : [],
    source: "live",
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
      data: { lines: [], anomalies: [] },
      source: "offline",
      isLoading: false,
      error: null,
      refetch: () => undefined,
    };
  }

  return {
    data: query.data ?? { lines: [], anomalies: [] },
    source: "live",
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
        throw new Error("Sign in before creating a work item.");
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


export function useDecideApproval() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (input: { approvalId: string; decision: "approved" | "rejected" }) =>
      decideApproval(input.approvalId, input.decision),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["approvals"] });
      void queryClient.invalidateQueries({ queryKey: ["work-items"] });
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
      void queryClient.invalidateQueries({ queryKey: ["inbox-detail"] });
    },
  });
}
