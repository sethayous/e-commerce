import type { Metadata } from "next";
import { Suspense } from "react";
import { ProductGrid } from "@/src/components/features/product-grid";
import { ProductFilters } from "@/src/components/features/product-filters";
import { ProductSort } from "@/src/components/features/product-sort";

interface Props {
  searchParams: Promise<{
    q?: string;
    category_id?: string;
    min_price?: string;
    max_price?: string;
    is_featured?: string;
    sort_by?: string;
    sort_dir?: string;
    page?: string;
  }>;
}

export async function generateMetadata({
  searchParams,
}: Props): Promise<Metadata> {
  const params = await searchParams;
  return {
    title: params.q ? `Search: "${params.q}"` : "All Products",
  };
}

export default async function ProductsPage({ searchParams }: Props) {
  const params = await searchParams;

  return (
    <div className="max-w-7xl mx-auto px-4 py-8">
      <div className="mb-6 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            {params.q ? `Results for "${params.q}"` : "All Products"}
          </h1>
        </div>
        <ProductSort searchParams={params} />
      </div>

      <div className="flex gap-8">
        {/* Filters sidebar */}
        <aside className="hidden lg:block w-52 shrink-0">
          <ProductFilters searchParams={params} />
        </aside>

        {/* Product grid — suspense boundary for streaming */}
        <div className="flex-1 min-w-0">
          <Suspense fallback={<ProductGridSkeleton />}>
            <ProductGrid searchParams={params} />
          </Suspense>
        </div>
      </div>
    </div>
  );
}

function ProductGridSkeleton() {
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4 animate-pulse">
      {Array.from({ length: 8 }).map((_, i) => (
        <div key={i} className="rounded-xl overflow-hidden">
          <div className="aspect-square bg-gray-200 dark:bg-gray-800" />
          <div className="p-3 space-y-2">
            <div className="h-4 bg-gray-200 dark:bg-gray-800 rounded w-3/4" />
            <div className="h-3 bg-gray-200 dark:bg-gray-800 rounded w-1/2" />
          </div>
        </div>
      ))}
    </div>
  );
}
