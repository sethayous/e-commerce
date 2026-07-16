"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import { couponsApi } from "@/src/lib/api/coupons";
import { ApiError } from "@/src/lib/api/client";
import type {
  CouponCreateRequest,
  CouponUpdateRequest,
} from "@/src/types/api";

const COUPONS_KEY = ["admin", "coupons"] as const;

export function useAdminCoupons(enabled = true) {
  return useQuery({
    queryKey: COUPONS_KEY,
    queryFn: () => couponsApi.list(200, true),
    enabled,
    refetchInterval: 5_000,
    refetchIntervalInBackground: true,
  });
}

export function useCreateCoupon() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: CouponCreateRequest) => couponsApi.create(payload),
    onSuccess: () => {
      toast.success("Coupon created");
      queryClient.invalidateQueries({ queryKey: COUPONS_KEY });
    },
    onError: (error: unknown) =>
      toast.error(
        error instanceof ApiError ? error.message : "Could not create coupon",
      ),
  });
}

export function useUpdateCoupon() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      couponId,
      payload,
    }: {
      couponId: string;
      payload: CouponUpdateRequest;
    }) => couponsApi.update(couponId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: COUPONS_KEY });
    },
    onError: (error: unknown) =>
      toast.error(
        error instanceof ApiError ? error.message : "Could not update coupon",
      ),
  });
}
