import type { Metadata } from "next";
import Link from "next/link";
import { BadgePercent, Clock3, Sparkles } from "lucide-react";
import { api } from "@/src/lib/api-client";
import { ProductCard } from "@/src/components/features/product-card";

export const metadata: Metadata = { title: "Deals & Offers – PhsarKhmer" };
export const revalidate = 120;

async function getDeals() {
  try {
    const result = await api.products.list({
      page_size: 100,
      sort_by: "view_count",
      sort_dir: "desc",
    });
    return result.items.filter(
      (product) =>
        product.sale_price &&
        parseFloat(product.sale_price) < parseFloat(product.base_price),
    );
  } catch {
    return [];
  }
}

export default async function DealsPage() {
  const deals = await getDeals();

  return (
    <div className="max-w-7xl mx-auto px-4 py-8">
      <div className="text-center mb-10">
        <span className="inline-flex items-center gap-1.5 bg-red-100 dark:bg-red-900/30 text-red-600 dark:text-red-400 text-xs font-bold uppercase tracking-widest px-3 py-1 rounded-full mb-3">
          <Clock3 className="h-3.5 w-3.5" />
          Limited Time
        </span>
        <h1 className="text-4xl font-bold text-gray-900 dark:text-white mb-3">
          Deals &amp; Offers
        </h1>
        <p className="text-gray-500 dark:text-gray-400 max-w-md mx-auto">
          Current markdowns from our vendors, based on the live sale prices in
          the catalog.
        </p>
      </div>

      <div className="mb-10 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <DealBenefit
          icon={<BadgePercent className="h-5 w-5" />}
          title="Verified sale prices"
          description="Every discount comes directly from the current product record."
        />
        <DealBenefit
          icon={<Sparkles className="h-5 w-5" />}
          title="Fresh catalog"
          description="The page refreshes regularly as vendors update their offers."
        />
        <DealBenefit
          icon={<Clock3 className="h-5 w-5" />}
          title="While stock lasts"
          description="Choose an available variant before a popular deal sells out."
        />
      </div>

      {deals.length > 0 ? (
        <>
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-xl font-bold text-gray-900 dark:text-white">
              {deals.length} deal{deals.length !== 1 ? "s" : ""} available
            </h2>
            <span className="text-sm text-red-500 font-medium">Hot prices</span>
          </div>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {deals.map((product, index) => (
              <ProductCard
                key={product.id}
                product={product}
                priority={index < 4}
              />
            ))}
          </div>
        </>
      ) : (
        <div className="text-center py-16">
          <span className="text-6xl" aria-hidden="true">
            🏷️
          </span>
          <h2 className="text-xl font-bold text-gray-900 dark:text-white mt-4 mb-2">
            No active sale prices right now
          </h2>
          <p className="text-gray-500 dark:text-gray-400 mb-6 max-w-sm mx-auto">
            Browse the full catalog while vendors prepare their next offers.
          </p>
          <Link
            href="/products"
            className="inline-block bg-orange-500 hover:bg-orange-600 text-white font-semibold px-8 py-3 rounded-xl transition-colors"
          >
            Browse All Products
          </Link>
        </div>
      )}
    </div>
  );
}

function DealBenefit({
  icon,
  title,
  description,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
}) {
  return (
    <div className="rounded-2xl border border-gray-100 bg-white p-5 dark:border-gray-800 dark:bg-gray-900">
      <div className="mb-3 inline-flex rounded-xl bg-orange-50 p-2.5 text-orange-600 dark:bg-orange-900/20 dark:text-orange-400">
        {icon}
      </div>
      <h2 className="font-semibold text-gray-900 dark:text-white">{title}</h2>
      <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
        {description}
      </p>
    </div>
  );
}
