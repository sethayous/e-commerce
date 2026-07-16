"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import {
  getCustomers,
  updateCustomerStatus,
} from "@/src/lib/api/admin";
import { ApiError } from "@/src/lib/api/client";

const CUSTOMERS_KEY = ["admin", "customers"] as const;
const DASHBOARD_KEY = ["admin", "dashboard"] as const;

export function useCustomers(enabled = true) {
  return useQuery({
    queryKey: CUSTOMERS_KEY,
    queryFn: () => getCustomers(100),
    select: (data) => data.items ?? [],
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

export function useToggleCustomerStatus() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, isActive }: { id: string; isActive: boolean }) =>
      updateCustomerStatus(id, !isActive),
    onSuccess: (_customer, variables) => {
      toast.success(
        variables.isActive ? "Customer deactivated" : "Customer activated",
      );
      queryClient.invalidateQueries({ queryKey: CUSTOMERS_KEY });
      queryClient.invalidateQueries({ queryKey: DASHBOARD_KEY });
    },
    onError: (error: unknown) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Failed to update customer status",
      );
    },
  });
}
