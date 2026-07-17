"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getOrderSummary,
  confirmVendorAbaPayment,
  getVendorOrders,
  updateVendorOrderStatus,
} from "@/src/lib/api/vendor";
import type { OrderStatus } from "@/src/types/vendor";

/** The vendor's most recent orders (latest 20), eagerly loaded with the rest of the dashboard. */
export function useVendorOrders(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "orders"],
    queryFn: () => getVendorOrders(20),
    select: (data) => data.items ?? [],
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

/** Order counts grouped by status, shown as pills above the tabs. */
export function useOrderSummary(enabled = true) {
  return useQuery({
    queryKey: ["vendor", "orders", "summary"],
    queryFn: getOrderSummary,
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

/** Advances an order through the vendor fulfillment workflow. */
export function useUpdateVendorOrderStatus() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({
      orderId,
      status,
    }: {
      orderId: string;
      status: OrderStatus;
    }) => updateVendorOrderStatus(orderId, status),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["vendor", "orders"] }),
        queryClient.invalidateQueries({ queryKey: ["vendor", "dashboard"] }),
        queryClient.invalidateQueries({
          queryKey: ["vendor", "orders", "summary"],
        }),
      ]);
    },
  });
}

export function useConfirmVendorAbaPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (orderId: string) => confirmVendorAbaPayment(orderId),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["vendor", "orders"] }),
        queryClient.invalidateQueries({ queryKey: ["vendor", "dashboard"] }),
        queryClient.invalidateQueries({
          queryKey: ["vendor", "orders", "summary"],
        }),
      ]);
    },
  });
}
