"use client";

import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { api } from "@/src/lib/api-client";
import { useIsAuthenticated } from "@/src/store/auth-store";
import type { ProductListItem } from "@/src/types/api";
import { ProductCard } from "./product-card";

interface RecommendationStripProps {
  productId?: string;
  title?: string;
  limit?: number;
}

const MAX_CATALOG_PAGES = 10;

async function hydrateRecommendedProducts(
  productIds: string[],
): Promise<ProductListItem[]> {
  if (productIds.length === 0) return [];

  const requested = new Set(productIds);
  const found = new Map<string, ProductListItem>();
  let page = 1;
  let pages = 1;

  while (
    page <= pages &&
    page <= MAX_CATALOG_PAGES &&
    found.size < requested.size
  ) {
    const response = await api.products.list({ page, page_size: 100 });
    pages = response.pages;
    for (const product of response.items) {
      if (requested.has(product.id)) found.set(product.id, product);
    }
    page += 1;
  }

  return productIds
    .map((productId) => found.get(productId))
    .filter((product): product is ProductListItem => product !== undefined);
}

export function RecommendationStrip({
  productId,
  title,
  limit = 8,
}: RecommendationStripProps) {
  const isAuthenticated = useIsAuthenticated();
  const enabled = Boolean(productId || isAuthenticated);

  const recommendationQuery = useQuery({
    queryKey: ["recommendations", productId ?? "personalized", limit],
    queryFn: () =>
      productId
        ? api.recommendations.similar(productId, limit)
        : api.recommendations.personalized(limit),
    enabled,
    staleTime: 5 * 60_000,
    retry: 1,
  });

  const productIds =
    recommendationQuery.data?.recommendations.map((item) => item.product_id) ??
    [];

  const catalogQuery = useQuery({
    queryKey: ["recommendation-products", productIds],
    queryFn: () => hydrateRecommendedProducts(productIds),
    enabled: productIds.length > 0,
    staleTime: 5 * 60_000,
  });

  const products = catalogQuery.data ?? [];
  if (!enabled || products.length === 0) return null;

  return (
    <section className="mx-auto max-w-7xl px-4 py-12">
      <div className="mb-6 flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-full bg-orange-100 text-orange-600 dark:bg-orange-900/30">
          <Sparkles className="h-5 w-5" />
        </span>
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-orange-600">
            AI recommendation
          </p>
          <h2 className="text-2xl font-bold text-gray-900 dark:text-white">
            {title ?? (productId ? "You may also like" : "Recommended for you")}
          </h2>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {products.slice(0, limit).map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </div>
    </section>
  );
}
