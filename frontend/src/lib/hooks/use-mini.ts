import { useQuery } from "@tanstack/react-query";

import { fetchMiniNotifications, fetchMiniSummary } from "@/lib/api/mini";
import { getAccessToken } from "@/lib/api/session";

export function useMiniSummary() {
  const token = getAccessToken();
  return useQuery({
    queryKey: ["mini", "summary", token],
    queryFn: fetchMiniSummary,
    enabled: Boolean(token),
    retry: false,
    staleTime: 30_000,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function useMiniNotifications(enabled: boolean) {
  const token = getAccessToken();
  return useQuery({
    queryKey: ["mini", "notifications", token],
    queryFn: fetchMiniNotifications,
    enabled: Boolean(token && enabled),
    retry: false,
    staleTime: 15_000,
    refetchInterval: enabled ? 60_000 : false,
  });
}
