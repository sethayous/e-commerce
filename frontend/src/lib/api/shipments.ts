import type { Shipment } from "@/src/types/api";
import { apiFetch } from "./client";

export const shipmentsApi = {
  forOrder: (orderId: string) =>
    apiFetch<Shipment>(`/shipments/orders/${orderId}`),
};
