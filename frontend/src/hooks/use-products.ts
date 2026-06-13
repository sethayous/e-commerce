import { useQuery, useInfiniteQuery } from "@tanstack/react-query";
import { api } from "@/src/lib/api-client";

export const productKeys = {
  all: ["products"] as const,
  list: (params: object) => [...productKeys.all, "list", params] as const,
  detail: (slug: string) => [...productKeys.all, "detail", slug] as const,
  similar: (id: string) => [...productKeys.all, "similar", id] as const,
};

export function useProductList(
  params: Parameters<typeof api.products.list>[0] = {},
) {
  return useQuery({
    queryKey: productKeys.list(params),
    queryFn: () => api.products.list(params),
    staleTime: 30_000,
  });
}

export function useProduct(slug: string) {
  return useQuery({
    queryKey: productKeys.detail(slug),
    queryFn: () => api.products.get(slug),
    enabled: !!slug,
    staleTime: 60_000,
  });
}

export function useSimilarProducts(productId: string, limit = 8) {
  return useQuery({
    queryKey: productKeys.similar(productId),
    queryFn: () => api.products.similar(productId, limit),
    enabled: !!productId,
    staleTime: 120_000,
  });
}
