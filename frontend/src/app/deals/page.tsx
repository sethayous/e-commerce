import type { Metadata } from "next";
import { api } from "@/src/lib/api-client";
import { ProductCard } from "@/src/components/features/product-card";

export const metadata: Metadata = { title: "Deals & Offers – SmartShop" };
export const revalidate = 120;

async function getDeals() {
  try {
    // Fetch a large batch and filter client-side for those with sale_price
    const result = await api.products.list({
      page_size: 100,
      sort_by: "view_count",
      sort_dir: "desc",
    });
    return result.items.filter(
      (p: any) =>
        p.sale_price && parseFloat(p.sale_price) < parseFloat(p.base_price),
    );
  } catch {
    return [];
  }
}

export default async function DealsPage() {
  const deals = await getDeals();

  return (
    <div className="max-w-7xl mx-auto px-4 py-8">
      {/* Header */}
      <div className="text-center mb-10">
        <span className="inline-block bg-red-100 dark:bg-red-900/30 text-red-600 dark:text-red-400 text-xs font-bold uppercase tracking-widest px-3 py-1 rounded-full mb-3">
          Limited Time
        </span>
        <h1 className="text-4xl font-bold text-gray-900 dark:text-white mb-3">
          Deals &amp; Offers
        </h1>
        <p className="text-gray-500 dark:text-gray-400 max-w-md mx-auto">
          Save big on our curated selection. Prices won&apos;t last — shop now
          before they&apos;re gone.
        </p>
      </div>

      {/* Promo banners */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-10">
        {[
          {
            code: "WELCOME10",
            label: "10% Off",
            desc: "Your first order",
            color: "from-orange-500 to-pink-500",
          },
          {
            code: "SAVE20",
            label: "$20 Off",
            desc: "Orders over $100",
            color: "from-purple-500 to-indigo-500",
          },
          {
            code: "FLASH50",
            label: "50% Off",
            desc: "Flash sale items",
            color: "from-green-500 to-teal-500",
          },
        ].map(({ code, label, desc, color }) => (
          <div
            key={code}
            className={`bg-gradient-to-r ${color} rounded-2xl p-5 text-white flex items-center justify-between`}
          >
            <div>
              <p className="font-bold text-2xl">{label}</p>
              <p className="text-white/80 text-sm">{desc}</p>
            </div>
            <div className="text-right">
              <p className="text-xs text-white/70 mb-1">Coupon code</p>
              <code className="bg-white/20 backdrop-blur-sm px-3 py-1 rounded-lg font-mono text-sm font-bold">
                {code}
              </code>
            </div>
          </div>
        ))}
      </div>

      {/* Deals grid */}
      {deals.length > 0 ? (
        <>
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-xl font-bold text-gray-900 dark:text-white">
              {deals.length} deal{deals.length !== 1 ? "s" : ""} available
            </h2>
            <span className="text-sm text-red-500 font-medium animate-pulse">
              🔥 Hot prices
            </span>
          </div>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {deals.map((product: any, i: number) => (
              <ProductCard
                key={product.id}
                product={product}
                priority={i < 4}
              />
            ))}
          </div>
        </>
      ) : (
        /* No active deals — show all products with coupon codes */
        <div className="text-center py-16">
          <span className="text-6xl">🏷️</span>
          <h2 className="text-xl font-bold text-gray-900 dark:text-white mt-4 mb-2">
            No sale prices active right now
          </h2>
          <p className="text-gray-500 dark:text-gray-400 mb-6 max-w-sm mx-auto">
            Use the coupon codes above at checkout to save on any order!
          </p>
          <a
            href="/products"
            className="inline-block bg-orange-500 hover:bg-orange-600 text-white font-semibold px-8 py-3 rounded-xl transition-colors"
          >
            Browse All Products
          </a>
        </div>
      )}
    </div>
  );
}
