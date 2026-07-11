import { api } from "@/src/lib/api-client";
import { ProductCard } from "@/src/components/features/product-card";
import { Pagination } from "@/src/components/ui/pagination";
import Link from "next/link";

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

export async function ProductGrid({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const page = parseInt(searchParams.page ?? "1", 10);

  try {
    const result = await api.products.list({
      q: searchParams.q,
      category_id: searchParams.category_id,
      min_price: searchParams.min_price
        ? parseFloat(searchParams.min_price)
        : undefined,
      max_price: searchParams.max_price
        ? parseFloat(searchParams.max_price)
        : undefined,
      is_featured: searchParams.is_featured === "true" ? true : undefined,
      page,
      page_size: 20,
      sort_by: (searchParams.sort_by as any) ?? "created_at",
      sort_dir: (searchParams.sort_dir as "asc" | "desc") ?? "desc",
    });

    if (result.items.length === 0) {
      return (
        <div className="flex flex-col items-center justify-center py-20 gap-4 text-center">
          <span className="text-5xl">🔍</span>
          <h2 className="font-semibold text-lg text-gray-900 dark:text-white">
            {searchParams.q
              ? `No results for "${searchParams.q}"`
              : "No products found"}
          </h2>
          <p className="text-sm text-gray-500">
            Try adjusting your filters or search terms.
          </p>
          <Link
            href="/products"
            className="text-sm font-medium text-orange-600 hover:text-orange-700"
          >
            Clear filters →
          </Link>
        </div>
      );
    }

    return (
      <div>
        <p className="text-sm text-gray-500 dark:text-gray-400 mb-4">
          {result.total.toLocaleString()} product{result.total !== 1 ? "s" : ""}
        </p>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
          {result.items.map((product, i) => (
            <ProductCard key={product.id} product={product} priority={i < 4} />
          ))}
        </div>
        {result.pages > 1 && (
          <div className="mt-10">
            <Pagination
              currentPage={result.page}
              totalPages={result.pages}
              searchParams={searchParams}
            />
          </div>
        )}
      </div>
    );
  } catch (err: any) {
    const isNetworkError =
      err?.code === "NETWORK_ERROR" || err?.message?.includes("Cannot reach");
    return (
      <div className="flex flex-col items-center justify-center py-20 gap-4 text-center">
        <span className="text-5xl">{isNetworkError ? "🔌" : "⚠️"}</span>
        <h2 className="font-semibold text-lg text-gray-900 dark:text-white">
          {isNetworkError ? "API not reachable" : "Could not load products"}
        </h2>
        <p className="text-sm text-gray-500 max-w-sm">
          {isNetworkError
            ? "The backend API is not responding. Make sure Docker is running and the API container is healthy."
            : (err?.message ??
              "An unexpected error occurred. Please refresh the page.")}
        </p>
        {isNetworkError && (
          <code className="text-xs bg-gray-100 dark:bg-gray-800 px-3 py-1 rounded">
            docker compose logs api
          </code>
        )}
      </div>
    );
  }
}
