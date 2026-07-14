import type { CartResponse } from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

export const cartApi = {
  get: () => apiFetch<CartResponse>("/cart"),
  addItem: (variantId: string, quantity = 1) =>
    apiFetch<CartResponse>("/cart/items", {
      method: "POST",
      body: jsonBody({ variant_id: variantId, quantity }),
    }),
  updateItem: (itemId: string, quantity: number) =>
    apiFetch<CartResponse>(`/cart/items/${itemId}`, {
      method: "PATCH",
      body: jsonBody({ quantity }),
    }),
  removeItem: (itemId: string) =>
    apiFetch<CartResponse>(`/cart/items/${itemId}`, { method: "DELETE" }),
  clear: () => apiFetch<void>("/cart", { method: "DELETE" }),
  applyCoupon: (code: string) =>
    apiFetch<CartResponse>("/cart/coupon", {
      method: "POST",
      body: jsonBody({ code }),
    }),
  removeCoupon: () =>
    apiFetch<CartResponse>("/cart/coupon", { method: "DELETE" }),
};
