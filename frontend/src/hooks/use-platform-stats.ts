"use client";
import { useQuery } from "@tanstack/react-query";
import { getAdminDashboard } from "@/src/lib/api/admin";

/**
 * Platform-wide KPI numbers for the dashboard header.
 * `enabled` lets the caller hold off fetching until useAdminGuard resolves.
 */
export function usePlatformStats(enabled = true) {
  return useQuery({
    queryKey: ["admin", "dashboard"],
    queryFn: getAdminDashboard,
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}
