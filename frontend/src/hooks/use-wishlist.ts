"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { api } from "@/src/lib/api";
import { useUser } from "@/src/store/auth-store";
import type {
  PaginatedResponse,
  WishlistIdsResponse,
  WishlistItem,
} from "@/src/types/api";

function wishlistIdsKey(userId: string | undefined) {
  return ["wishlist", "ids", userId] as const;
}

function wishlistItemsKey(userId: string | undefined) {
  return ["wishlist", "items", userId] as const;
}

export function useWishlistIds() {
  const user = useUser();
  const isCustomer = user?.role === "customer";

  return useQuery({
    queryKey: wishlistIdsKey(user?.id),
    queryFn: api.wishlist.ids,
    enabled: isCustomer,
    staleTime: 30_000,
    refetchOnWindowFocus: true,
  });
}

export function useWishlistItems(page = 1, pageSize = 100) {
  const user = useUser();
  const isCustomer = user?.role === "customer";

  return useQuery({
    queryKey: [...wishlistItemsKey(user?.id), page, pageSize],
    queryFn: () => api.wishlist.list({ page, page_size: pageSize }),
    enabled: isCustomer,
    staleTime: 15_000,
    refetchOnWindowFocus: true,
  });
}

export function useWishlistToggle(productId: string) {
  const queryClient = useQueryClient();
  const user = useUser();
  const idsQuery = useWishlistIds();
  const isCustomer = user?.role === "customer";
  const idsKey = wishlistIdsKey(user?.id);
  const itemsKey = wishlistItemsKey(user?.id);
  const isWishlisted = idsQuery.data?.product_ids.includes(productId) ?? false;

  const mutation = useMutation({
    mutationFn: async (nextWishlisted: boolean) => {
      if (nextWishlisted) return api.wishlist.add(productId);
      await api.wishlist.remove(productId);
      return null;
    },
    onMutate: async (nextWishlisted) => {
      await queryClient.cancelQueries({ queryKey: idsKey });
      const previous = queryClient.getQueryData<WishlistIdsResponse>(idsKey);
      const currentIds = previous?.product_ids ?? [];
      const productIds = nextWishlisted
        ? Array.from(new Set([productId, ...currentIds]))
        : currentIds.filter((id) => id !== productId);

      queryClient.setQueryData<WishlistIdsResponse>(idsKey, {
        product_ids: productIds,
      });
      return { previous };
    },
    onError: (_error, _nextWishlisted, context) => {
      if (context?.previous) {
        queryClient.setQueryData(idsKey, context.previous);
      }
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: idsKey });
      void queryClient.invalidateQueries({ queryKey: itemsKey });
    },
  });

  return {
    isCustomer,
    isWishlisted,
    isLoading: idsQuery.isLoading,
    isUpdating: mutation.isPending,
    toggle: () => mutation.mutateAsync(!isWishlisted),
  };
}

export function removeWishlistItemFromCaches(
  queryClient: QueryClient,
  userId: string,
  productId: string,
) {
  const idsKey = wishlistIdsKey(userId);
  const itemsKey = wishlistItemsKey(userId);

  queryClient.setQueryData<WishlistIdsResponse>(idsKey, (current) => ({
    product_ids: (current?.product_ids ?? []).filter((id) => id !== productId),
  }));

  queryClient.setQueriesData<PaginatedResponse<WishlistItem>>(
    { queryKey: itemsKey },
    (current) =>
      current
        ? {
            ...current,
            items: current.items.filter((item) => item.product_id !== productId),
            total: Math.max(0, current.total - 1),
          }
        : current,
  );
}
