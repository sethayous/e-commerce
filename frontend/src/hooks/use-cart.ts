/** React Query hooks for variant-based cart operations. */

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
  const queryClient = useQueryClient();
  const addItem = useCartStore((state) => state.addItem);

  return useMutation({
    mutationFn: ({
      variantId,
      quantity = 1,
    }: {
      variantId: string;
      quantity?: number;
    }) => addItem(variantId, quantity),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: cartKeys.all });
    },
    onError: (error: Error) => {
      toast.error(error.message || "Could not add item");
    },
  });
}

export function useRemoveFromCart() {
  const queryClient = useQueryClient();
  const removeItem = useCartStore((state) => state.removeItem);

  return useMutation({
    mutationFn: (itemId: string) => removeItem(itemId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: cartKeys.all });
    },
    onError: (error: Error) => {
      toast.error(error.message || "Could not remove item");
    },
  });
}
