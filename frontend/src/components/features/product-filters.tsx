"use client";

import { useRouter } from "next/navigation";

interface SearchParams {
  q?: string;
  category_id?: string;
  min_price?: string;
  max_price?: string;
  is_featured?: string;
  sort_by?: string;
  sort_dir?: string;
  page?: string;
}

interface Props {
  searchParams: SearchParams;
}

const PRICE_RANGES = [
  { label: "All Prices", min: "", max: "" },
  { label: "Under $25", min: "0", max: "25" },
  { label: "$25 – $100", min: "25", max: "100" },
  { label: "$100 – $500", min: "100", max: "500" },
  { label: "Over $500", min: "500", max: "" },
];

export function ProductFilters({ searchParams }: Props) {
  const router = useRouter();

  function buildHref(updates: Partial<SearchParams>) {
    const params = new URLSearchParams();
    const merged = { ...searchParams, page: "1", ...updates };
    Object.entries(merged).forEach(([k, v]) => {
      if (v) params.set(k, v);
    });
    return `/products?${params.toString()}`;
  }

  const currentMin = searchParams.min_price ?? "";
  const currentMax = searchParams.max_price ?? "";
  const currentPriceLabel =
    PRICE_RANGES.find((r) => r.min === currentMin && r.max === currentMax)
      ?.label ?? "All Prices";

  return (
    <div className="space-y-6">
      {/* Featured toggle */}
      <div>
        <h3 className="font-semibold text-gray-900 dark:text-white mb-3 text-sm uppercase tracking-wide">
          Collection
        </h3>
        <div className="space-y-1">
          {[
            { label: "All Products", value: "" },
            { label: "⭐ Featured Only", value: "true" },
          ].map(({ label, value }) => (
            <button
              key={label}
              onClick={() => router.push(buildHref({ is_featured: value }))}
              className={`w-full text-left text-sm px-3 py-2 rounded-lg transition-colors ${
                (searchParams.is_featured ?? "") === value
                  ? "bg-brand-50 text-brand-700 font-medium dark:bg-brand-900/30 dark:text-brand-300"
                  : "text-gray-600 dark:text-gray-400 hover:bg-gray-50 dark:hover:bg-gray-800"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Price range */}
      <div>
        <h3 className="font-semibold text-gray-900 dark:text-white mb-3 text-sm uppercase tracking-wide">
          Price
        </h3>
        <div className="space-y-1">
          {PRICE_RANGES.map(({ label, min, max }) => (
            <button
              key={label}
              onClick={() =>
                router.push(buildHref({ min_price: min, max_price: max }))
              }
              className={`w-full text-left text-sm px-3 py-2 rounded-lg transition-colors ${
                label === currentPriceLabel
                  ? "bg-brand-50 text-brand-700 font-medium dark:bg-brand-900/30 dark:text-brand-300"
                  : "text-gray-600 dark:text-gray-400 hover:bg-gray-50 dark:hover:bg-gray-800"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Clear filters */}
      {(searchParams.category_id ||
        searchParams.min_price ||
        searchParams.is_featured ||
        searchParams.q) && (
        <button
          onClick={() => router.push("/products")}
          className="w-full text-sm text-red-500 hover:text-red-600 font-medium py-2 border border-red-100 dark:border-red-900/30 rounded-lg hover:bg-red-50 dark:hover:bg-red-950/20 transition-colors"
        >
          ✕ Clear all filters
        </button>
      )}
    </div>
  );
}
