/**
 * React Query hooks for cart operations.
 * Cart mutations use optimistic updates for instant UI feedback.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { useCartStore } from "@/src/store/cart-store";

export const cartKeys = {
  all: ["cart"] as const,
  detail: () => [...cartKeys.all, "detail"] as const,
};

export function useCart() {
  return useQuery({
    queryKey: cartKeys.detail(),
    queryFn: () => api.cart.get(),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useAddToCart() {
  const qc = useQueryClient();
  const addItem = useCartStore((s) => s.addItem);
  return useMutation({
    mutationFn: ({
      productId,
      quantity = 1,
      variantId,
    }: {
      productId: string;
      quantity?: number;
      variantId?: string;
    }) => addItem(productId, quantity, variantId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: cartKeys.all });
    },
    onError: (e: any) => toast.error(e.message ?? "Could not add item"),
  });
}

export function useRemoveFromCart() {
  const qc = useQueryClient();
  const removeItem = useCartStore((s) => s.removeItem);
  return useMutation({
    mutationFn: (itemId: string) => removeItem(itemId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: cartKeys.all });
    },
    onError: (e: any) => toast.error(e.message ?? "Could not remove item"),
  });
}
