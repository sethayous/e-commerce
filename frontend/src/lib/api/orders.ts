import type {
  CheckoutRequest,
  OrderResponse,
  OrderStatus,
  PaginatedResponse,
} from "@/src/types/api";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const ordersApi = {
  list: (
    params: { page?: number; page_size?: number; status?: OrderStatus } = {},
  ) =>
    apiFetch<PaginatedResponse<OrderResponse>>(
      `/orders${buildQuery(params)}`,
    ),
  get: (orderId: string) => apiFetch<OrderResponse>(`/orders/${orderId}`),
  checkout: (payload: CheckoutRequest) =>
    apiFetch<OrderResponse>("/orders/checkout", {
      method: "POST",
      body: jsonBody(payload),
    }),
  cancel: (orderId: string) =>
    apiFetch<OrderResponse>(`/orders/${orderId}/cancel`, { method: "POST" }),
};
