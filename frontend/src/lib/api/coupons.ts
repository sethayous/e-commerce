import type { Coupon } from "@/src/types/api";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const couponsApi = {
  validate: (code: string, subtotal: number) =>
    apiFetch<Record<string, unknown>>(
      `/coupons/validate${buildQuery({ subtotal })}`,
      { method: "POST", body: jsonBody({ code }) },
    ),
  list: (limit = 100) =>
    apiFetch<Coupon[]>(`/coupons${buildQuery({ limit })}`),
};
