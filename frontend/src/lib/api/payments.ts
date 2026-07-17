import type {
  AbaPaymentSubmissionResponse,
  Payment,
  PaymentCompletionRequest,
  PaymentInitiationResponse,
  PaymentProcessRequest,
} from "@/src/types/api";
import { apiFetch, jsonBody } from "./client";

export const paymentsApi = {
  process: (payload: PaymentProcessRequest) =>
    apiFetch<PaymentInitiationResponse>("/payments/process", {
      method: "POST",
      body: jsonBody(payload),
    }),
  complete: (payload: PaymentCompletionRequest) =>
    apiFetch<Payment>("/payments/complete", {
      method: "POST",
      body: jsonBody(payload),
    }),
  forOrder: (orderId: string) =>
    apiFetch<Payment>(`/payments/orders/${orderId}`),
  markAbaSubmitted: (orderId: string) =>
    apiFetch<AbaPaymentSubmissionResponse>(
      `/payments/orders/${orderId}/aba-submitted`,
      { method: "POST" },
    ),
};
