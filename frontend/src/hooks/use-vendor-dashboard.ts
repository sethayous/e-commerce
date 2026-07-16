"use client";
import { useQuery } from "@tanstack/react-query";
import { getVendorDashboard } from "@/src/lib/api/vendor";

/** Vendor's summary KPIs. `enabled` lets the caller hold off until useVendorGuard resolves. */
export function useVendorDashboard(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "dashboard"],
    queryFn: getVendorDashboard,
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}
