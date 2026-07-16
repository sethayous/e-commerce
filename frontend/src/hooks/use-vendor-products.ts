"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteProduct, getVendorProducts } from "@/src/lib/api/vendor";
import type { VendorProduct } from "@/src/types/vendor";

/**
 * The vendor's active products, optionally filtered by search, cached per
 * search term. Unlike the dashboard/orders/revenue queries, this one has
 * no `enabled` flag — it's only ever called from ProductsTab, which is
 * only mounted while the Products tab is active, so mounting itself is
 * the gate (matches the original page's lazy `loadProducts()` behavior).
 */
export function useVendorProducts(search: string) {
  return useQuery({
    queryKey: ["vendor", "products", search],
    queryFn: () => getVendorProducts({ search, pageSize: 100 }),
    select: (data) => (data.items ?? []).filter((p) => p.is_active),
    refetchInterval: 10_000,
    refetchIntervalInBackground: true,
  });
}

/**
 * Deletes (deactivates) a product and removes it from every cached
 * products list right away — matches the original page's instant local
 * removal instead of waiting on a refetch.
 */
export function useDeleteProduct() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (productId: string) => deleteProduct(productId),
    onSuccess: (_data, productId) => {
      queryClient.setQueriesData<VendorProduct[]>(
        { queryKey: ["vendor", "products"] },
        (old) => old?.filter((p) => p.id !== productId),
      );
    },
  });
}
