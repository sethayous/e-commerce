"use client";
import { useQuery } from "@tanstack/react-query";
import { getStoreDetail, getStoreReports } from "@/src/lib/api/admin";

/**
 * Per-vendor revenue summaries, used by the Overview chart and the
 * Store Reports tab. `enabled` lets the caller hold off until
 * useAdminGuard resolves.
 */
export function useStoreReports(days = 30, enabled = true) {
  return useQuery({
    queryKey: ["admin", "store-reports", days],
    queryFn: () => getStoreReports(days),
    select: (data) => (Array.isArray(data) ? data : []),
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

/**
 * Drill-down detail for a single store. Only fetches once a vendorId is
 * selected, and — unlike the original page — caches per vendor, so
 * re-expanding a row you've already opened is instant instead of
 * re-fetching every time.
 */
export function useStoreDetail(vendorId: string | null, days = 30) {
  return useQuery({
    queryKey: ["admin", "store-detail", vendorId, days],
    queryFn: () => getStoreDetail(vendorId as string, days),
    enabled: !!vendorId,
  });
}
