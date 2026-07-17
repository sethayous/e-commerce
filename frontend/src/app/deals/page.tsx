import type { Metadata } from "next";
import Link from "next/link";
import { BadgePercent, Clock3, Sparkles, TicketPercent } from "lucide-react";
import { api } from "@/src/lib/api-client";
import { ProductCard } from "@/src/components/features/product-card";
import { CouponCard } from "@/src/components/features/coupon-card";

export const metadata: Metadata = { title: "Deals & Offers – PhsarKhmer" };
export const dynamic = "force-dynamic";

async function getDealsAndCoupons() {
  const [productsResult, couponsResult] = await Promise.allSettled([
    api.products.list({
      page_size: 100,
      sort_by: "view_count",
      sort_dir: "desc",
    }),
    api.coupons.active(500),
  ]);

  const deals =
    productsResult.status === "fulfilled"
      ? productsResult.value.items.filter(
          (product) =>
            product.sale_price &&
            parseFloat(product.sale_price) < parseFloat(product.base_price),
        )
      : [];
  const coupons =
    couponsResult.status === "fulfilled" ? couponsResult.value : [];

  return { deals, coupons };
}

export default async function DealsPage() {
  const { deals, coupons } = await getDealsAndCoupons();

  return (
    <div className="mx-auto max-w-7xl px-4 py-8">
      <div className="mb-10 text-center">
        <span className="mb-3 inline-flex items-center gap-1.5 rounded-full bg-red-100 px-3 py-1 text-xs font-bold uppercase tracking-widest text-red-600 dark:bg-red-900/30 dark:text-red-400">
          <Clock3 className="h-3.5 w-3.5" />
          Limited Time
        </span>
        <h1 className="mb-3 text-4xl font-bold text-gray-900 dark:text-white">
          Deals &amp; Offers
        </h1>
        <p className="mx-auto max-w-xl text-gray-500 dark:text-gray-400">
          Browse every currently available coupon and the latest discounted
          products from PhsarKhmer stores.
        </p>
      </div>

      <div className="mb-10 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <DealBenefit
          icon={<BadgePercent className="h-5 w-5" />}
          title="Verified sale prices"
          description="Every discount comes directly from the current product record."
        />
        <DealBenefit
          icon={<TicketPercent className="h-5 w-5" />}
          title="Active coupon codes"
          description="Copy a code here and apply it during checkout."
        />
        <DealBenefit
          icon={<Sparkles className="h-5 w-5" />}
          title="Fresh offers"
          description="The page refreshes regularly as admins and vendors update offers."
        />
      </div>

      <section className="mb-14">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-bold uppercase tracking-widest text-orange-500">
              Save at checkout
            </p>
            <h2 className="mt-1 text-2xl font-bold text-gray-900 dark:text-white">
              All Available Coupons
            </h2>
          </div>
          <span className="rounded-full bg-orange-50 px-3 py-1 text-sm font-semibold text-orange-600 dark:bg-orange-950/30 dark:text-orange-300">
            {coupons.length} active
          </span>
        </div>

        {coupons.length > 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {coupons.map((coupon) => (
              <CouponCard key={coupon.id} coupon={coupon} />
            ))}
          </div>
        ) : (
          <div className="rounded-2xl border border-dashed border-gray-200 py-12 text-center dark:border-gray-700">
            <TicketPercent className="mx-auto h-11 w-11 text-gray-300" />
            <h3 className="mt-3 font-semibold text-gray-900 dark:text-white">
              No active coupons right now
            </h3>
            <p className="mt-1 text-sm text-gray-500">
              New coupon codes will appear here automatically.
            </p>
          </div>
        )}
      </section>

      <section>
        <div className="mb-6 flex items-center justify-between">
          <div>
            <p className="text-xs font-bold uppercase tracking-widest text-red-500">
              Product markdowns
            </p>
            <h2 className="mt-1 text-2xl font-bold text-gray-900 dark:text-white">
              Discounted Products
            </h2>
          </div>
          {deals.length > 0 && (
            <span className="text-sm font-medium text-red-500">
              {deals.length} deal{deals.length === 1 ? "" : "s"}
            </span>
          )}
        </div>

        {deals.length > 0 ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {deals.map((product, index) => (
              <ProductCard key={product.id} product={product} priority={index < 4} />
            ))}
          </div>
        ) : (
          <div className="py-16 text-center">
            <span className="text-6xl" aria-hidden="true">
              🏷️
            </span>
            <h2 className="mb-2 mt-4 text-xl font-bold text-gray-900 dark:text-white">
              No active sale prices right now
            </h2>
            <p className="mx-auto mb-6 max-w-sm text-gray-500 dark:text-gray-400">
              Coupons above can still be used when their order requirements are met.
            </p>
            <Link
              href="/products"
              className="inline-block rounded-xl bg-orange-500 px-8 py-3 font-semibold text-white transition-colors hover:bg-orange-600"
            >
              Browse All Products
            </Link>
          </div>
        )}
      </section>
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
