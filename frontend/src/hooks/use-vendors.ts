"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import {
  createVendor,
  getVendors,
  updateVendorStatus,
} from "@/src/lib/api/admin";
import { ApiError } from "@/src/lib/api/client";
import type { VendorForm } from "@/src/lib/validations/vendor";

const VENDORS_KEY = ["admin", "vendors"] as const;
const DASHBOARD_KEY = ["admin", "dashboard"] as const;

/** Vendor accounts list. `enabled` lets the caller hold off until useAdminGuard resolves. */
export function useVendors(enabled = true) {
  return useQuery({
    queryKey: VENDORS_KEY,
    queryFn: () => getVendors(100),
    select: (data) => data.items ?? [],
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

/** Creates a vendor account, toasts the result, and refreshes the vendor list + KPI counts. */
export function useCreateVendor() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: VendorForm) => createVendor(data),
    onSuccess: (_vendor, variables) => {
      toast.success(`Vendor "${variables.full_name}" created!`);
      queryClient.invalidateQueries({ queryKey: VENDORS_KEY });
      queryClient.invalidateQueries({ queryKey: DASHBOARD_KEY });
    },
    onError: (error: unknown) => {
      const message =
        error instanceof ApiError ? error.message : "Failed to create vendor";
      toast.error(message);
    },
  });
}

/**
 * Activates/deactivates a vendor account.
 * NOTE: the original page always showed a success toast even if the PATCH
 * failed, since it wasn't checking the response. This version toasts an
 * error instead when that happens.
 */
export function useToggleVendorStatus() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, isActive }: { id: string; isActive: boolean }) =>
      updateVendorStatus(id, !isActive),
    onSuccess: (_vendor, variables) => {
      toast.success(
        variables.isActive ? "Vendor deactivated" : "Vendor activated",
      );
      queryClient.invalidateQueries({ queryKey: VENDORS_KEY });
      queryClient.invalidateQueries({ queryKey: DASHBOARD_KEY });
    },
    onError: (error: unknown) => {
      const message =
        error instanceof ApiError
          ? error.message
          : "Failed to update vendor status";
      toast.error(message);
    },
  });
}
