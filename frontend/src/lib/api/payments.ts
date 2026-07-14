import type { Payment, PaymentProcessRequest } from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

export const paymentsApi = {
  process: (payload: PaymentProcessRequest) =>
    apiFetch<Payment>("/payments/process", {
      method: "POST",
      body: jsonBody(payload),
    }),
  forOrder: (orderId: string) =>
    apiFetch<Payment>(`/payments/orders/${orderId}`),
};
