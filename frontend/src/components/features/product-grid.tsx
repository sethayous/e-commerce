import Link from "next/link";
import { api, ApiError } from "@/src/lib/api-client";
import { ProductCard } from "@/src/components/features/product-card";
import { Pagination } from "@/src/components/ui/pagination";
import type { PaginatedResponse, ProductListItem, ProductSortBy, SortDirection } from "@/src/types/api";

interface SearchParams {
  [key: string]: string | undefined;
  q?: string;
  category_id?: string;
  min_price?: string;
  max_price?: string;
  is_featured?: string;
  sort_by?: string;
  sort_dir?: string;
  page?: string;
}

const SORT_FIELDS = new Set<ProductSortBy>([
  "created_at",
  "base_price",
  "average_rating",
  "view_count",
]);

function parseSortBy(value?: string): ProductSortBy {
  return value && SORT_FIELDS.has(value as ProductSortBy)
    ? (value as ProductSortBy)
    : "created_at";
}

function parseSortDirection(value?: string): SortDirection {
  return value === "asc" ? "asc" : "desc";
}

export async function ProductGrid({ searchParams }: { searchParams: SearchParams }) {
  let result: PaginatedResponse<ProductListItem> | null = null;
  let error: unknown = null;

  try {
    result = await api.products.list({
      q: searchParams.q,
      category_id: searchParams.category_id,
      min_price: searchParams.min_price ? Number(searchParams.min_price) : undefined,
      max_price: searchParams.max_price ? Number(searchParams.max_price) : undefined,
      is_featured: searchParams.is_featured === "true" ? true : undefined,
      page: Number.parseInt(searchParams.page ?? "1", 10),
      page_size: 20,
      sort_by: parseSortBy(searchParams.sort_by),
      sort_dir: parseSortDirection(searchParams.sort_dir),
    });
  } catch (caught) {
    error = caught;
  }

  if (error || !result) {
    const isNetworkError =
      error instanceof ApiError
        ? error.code === "NETWORK_ERROR"
        : error instanceof Error && error.message.includes("Cannot reach");
    const message = error instanceof Error ? error.message : "An unexpected error occurred.";
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-20 text-center">
        <span className="text-5xl">{isNetworkError ? "🔌" : "⚠️"}</span>
        <h2 className="text-lg font-semibold text-gray-900 dark:text-white">
          {isNetworkError ? "API not reachable" : "Could not load products"}
        </h2>
        <p className="max-w-sm text-sm text-gray-500">{message}</p>
      </div>
    );
  }

  if (result.items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 py-20 text-center">
        <span className="text-5xl">🔍</span>
        <h2 className="text-lg font-semibold text-gray-900 dark:text-white">
          {searchParams.q ? `No results for "${searchParams.q}"` : "No products found"}
        </h2>
        <p className="text-sm text-gray-500">Try adjusting your filters or search terms.</p>
        <Link href="/products" className="text-sm font-medium text-orange-600 hover:text-orange-700">Clear filters →</Link>
      </div>
    );
  }

  return (
    <div>
      <p className="mb-4 text-sm text-gray-500 dark:text-gray-400">
        {result.total.toLocaleString()} product{result.total !== 1 ? "s" : ""}
      </p>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
        {result.items.map((product, index) => (
          <ProductCard key={product.id} product={product} priority={index < 4} />
        ))}
      </div>
      {result.pages > 1 && (
        <div className="mt-10">
          <Pagination currentPage={result.page} totalPages={result.pages} searchParams={searchParams} />
        </div>
      )}
    </div>
  );
}
