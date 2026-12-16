import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addInboxComment,
  assignInboxItem,
  createInboxItem,
  fetchInboxDetail,
  fetchInboxItems,
  fetchInboxPoll,
  reopenInboxItem,
  resolveInboxItem,
  setInboxPriority,
  setInboxStatus,
  type InboxItemType,
  type InboxQuery,
  type InboxWorkItemInput,
} from "@/lib/api/inbox";
import { getAccessToken } from "@/lib/api/session";
import type { WorkItemPriority } from "@/lib/domain-types";

function invalidateInbox(queryClient: ReturnType<typeof useQueryClient>) {
  void queryClient.invalidateQueries({ queryKey: ["inbox"] });
  void queryClient.invalidateQueries({ queryKey: ["inbox-detail"] });
  void queryClient.invalidateQueries({ queryKey: ["work-items"] });
  void queryClient.invalidateQueries({ queryKey: ["approvals"] });
}

export function useInbox(query: InboxQuery, enabled = true) {
  const token = getAccessToken();
  return useQuery({
    queryKey: ["inbox", token, query],
    queryFn: () => fetchInboxItems(query),
    enabled: Boolean(token && enabled),
    retry: false,
    placeholderData: (previous) => previous,
  });
}

export function useInboxPoll() {
  const token = getAccessToken();
  return useQuery({
    queryKey: ["inbox", "poll", token],
    queryFn: fetchInboxPoll,
    enabled: Boolean(token),
    retry: false,
    refetchInterval: 60_000,
    staleTime: 30_000,
  });
}

export function useInboxDetail(itemType: InboxItemType | null, itemId: string | null) {
  const token = getAccessToken();
  return useQuery({
    queryKey: ["inbox-detail", token, itemType, itemId],
    queryFn: () => fetchInboxDetail(itemType as InboxItemType, itemId as string),
    enabled: Boolean(token && itemType && itemId),
    retry: false,
  });
}

export function useCreateInboxItem() {
  const queryClient = useQueryClient();
  const token = getAccessToken();
  return useMutation({
    mutationFn: async (input: InboxWorkItemInput) => {
      if (!token) throw new Error("Sign in before creating a work item.");
      return createInboxItem(input);
    },
    onSuccess: () => invalidateInbox(queryClient),
  });
}

export function useAssignInboxItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      itemType: InboxItemType;
      itemId: string;
      assignedEmployeeId: string | null;
    }) => assignInboxItem(input.itemType, input.itemId, input.assignedEmployeeId),
    onSuccess: () => invalidateInbox(queryClient),
  });
}

export function useSetInboxPriority() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      itemType: InboxItemType;
      itemId: string;
      priority: WorkItemPriority;
    }) => setInboxPriority(input.itemType, input.itemId, input.priority),
    onSuccess: () => invalidateInbox(queryClient),
  });
}

export function useSetInboxStatus() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: {
      itemType: InboxItemType;
      itemId: string;
      status: string;
      note?: string;
    }) => setInboxStatus(input.itemType, input.itemId, input.status, input.note),
    onSuccess: () => invalidateInbox(queryClient),
  });
}

export function useResolveInboxItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { itemType: InboxItemType; itemId: string; note?: string }) =>
      resolveInboxItem(input.itemType, input.itemId, input.note),
    onSuccess: () => invalidateInbox(queryClient),
  });
}

export function useReopenInboxItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { itemType: InboxItemType; itemId: string; note?: string }) =>
      reopenInboxItem(input.itemType, input.itemId, input.note),
    onSuccess: () => invalidateInbox(queryClient),
  });
}

export function useAddInboxComment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { itemType: InboxItemType; itemId: string; body: string }) =>
      addInboxComment(input.itemType, input.itemId, input.body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["inbox-detail"] });
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
}
