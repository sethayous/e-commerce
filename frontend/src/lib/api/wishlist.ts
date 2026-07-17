import type {
  PaginatedResponse,
  WishlistIdsResponse,
  WishlistItem,
} from "@/src/types/api";
import { apiFetch, buildQuery } from "./client";

export const wishlistApi = {
  list: (params: { page?: number; page_size?: number } = {}) =>
    apiFetch<PaginatedResponse<WishlistItem>>(
      `/wishlist${buildQuery(params as Record<string, unknown>)}`,
    ),
  ids: () => apiFetch<WishlistIdsResponse>("/wishlist/ids"),
  add: (productId: string) =>
    apiFetch<WishlistItem>(`/wishlist/${encodeURIComponent(productId)}`, {
      method: "POST",
    }),
  remove: (productId: string) =>
    apiFetch<void>(`/wishlist/${encodeURIComponent(productId)}`, {
      method: "DELETE",
    }),
};
