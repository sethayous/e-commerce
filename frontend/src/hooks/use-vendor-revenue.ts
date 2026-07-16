"use client";
import { useQuery } from "@tanstack/react-query";
import { getDailyRevenue, getMonthlyRevenue } from "@/src/lib/api/vendor";

/** Daily revenue points for the Overview tab's line chart. */
export function useDailyRevenue(days = 30, enabled = true) {
  return useQuery({
    queryKey: ["vendor", "revenue", "daily", days],
    queryFn: () => getDailyRevenue(days),
    select: (data) => (Array.isArray(data) ? data : []),
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

/** Monthly revenue points for the Overview tab's bar chart. */
export function useMonthlyRevenue(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "revenue", "monthly"],
    queryFn: getMonthlyRevenue,
    select: (data) => (Array.isArray(data) ? data : []),
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}
