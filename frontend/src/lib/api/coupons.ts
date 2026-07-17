import type {
  Coupon,
  CouponCreateRequest,
  CouponPublic,
  CouponUpdateRequest,
} from "@/src/types/api";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const couponsApi = {
  active: (limit = 100) =>
    apiFetch<CouponPublic[]>(`/coupons/active${buildQuery({ limit })}`),
  validate: (code: string, subtotal: number) =>
    apiFetch<Record<string, unknown>>(
      `/coupons/validate${buildQuery({ subtotal })}`,
      { method: "POST", body: jsonBody({ code }) },
    ),
  list: (limit = 100, includeInactive = false) =>
    apiFetch<Coupon[]>(
      `/coupons${buildQuery({ limit, include_inactive: includeInactive })}`,
    ),
  create: (payload: CouponCreateRequest) =>
    apiFetch<Coupon>("/coupons", {
      method: "POST",
      body: jsonBody(payload),
    }),
  update: (couponId: string, payload: CouponUpdateRequest) =>
    apiFetch<Coupon>(`/coupons/${couponId}`, {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  deactivate: (couponId: string) =>
    apiFetch<Coupon>(`/coupons/${couponId}`, { method: "DELETE" }),
};
