import type {
  Inventory,
  InventoryAdjustmentRequest,
  InventoryTransaction,
  InventoryUpdateRequest,
  PaginatedResponse,
} from "@/src/types/api";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const inventoryApi = {
  getByVariant: (variantId: string) =>
    apiFetch<Inventory>(`/inventory/variants/${variantId}`),
  createForVariant: (variantId: string, payload: InventoryUpdateRequest = {}) =>
    apiFetch<Inventory>(`/inventory/variants/${variantId}`, {
      method: "POST",
      body: jsonBody(payload),
    }),
  update: (variantId: string, payload: InventoryUpdateRequest) =>
    apiFetch<Inventory>(`/inventory/variants/${variantId}`, {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  adjust: (variantId: string, payload: InventoryAdjustmentRequest) =>
    apiFetch<Inventory>(`/inventory/variants/${variantId}/adjustments`, {
      method: "POST",
      body: jsonBody(payload),
    }),
  transactions: (variantId: string, page = 1, pageSize = 20) =>
    apiFetch<PaginatedResponse<InventoryTransaction>>(
      `/inventory/variants/${variantId}/transactions${buildQuery({ page, page_size: pageSize })}`,
    ),
};
