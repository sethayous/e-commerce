"use client";
import { useQuery } from "@tanstack/react-query";
import { getOrderSummary, getVendorOrders } from "@/src/lib/api/vendor";

/** The vendor's most recent orders (latest 20), eagerly loaded with the rest of the dashboard. */
export function useVendorOrders(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "orders"],
    queryFn: () => getVendorOrders(20),
    select: (data) => data.items ?? [],
    enabled,
  });
}

/** Order counts grouped by status, shown as pills above the tabs. */
export function useOrderSummary(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "orders", "summary"],
    queryFn: getOrderSummary,
    enabled,
  });
}
