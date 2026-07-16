import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/src/lib/api-client";
import { ProductCard } from "@/src/components/features/product-card";
import { CategoryGrid } from "@/src/components/features/category-grid";
import { HeroSection } from "@/src/components/features/hero-section";
import { RecommendationStrip } from "@/src/components/features/recommendation-strip";
import { RoleHomeRedirect } from "@/src/components/auth/role-home-redirect";

export const metadata: Metadata = {
  title: "PhsarKhmer Smart E-Commerce – AI-Powered Shopping",
};

export const revalidate = 60;

async function getFeaturedProducts() {
  try {
    const result = await api.products.list({ is_featured: true, page_size: 8 });
    return result.items;
  } catch {
    return [];
  }
}

async function getCategories() {
  try {
    return await api.categories.list();
  } catch {
    return [];
  }
}

export default async function HomePage() {
  const [featuredProducts, categories] = await Promise.all([
    getFeaturedProducts(),
    getCategories(),
  ]);

  return (
    <div>
      <RoleHomeRedirect />
      <HeroSection />

      {/* Categories */}
      <section className="py-16 px-4 max-w-7xl mx-auto">
        <div className="flex items-end justify-between mb-8">
          <div>
            <p className="text-orange-600 font-semibold text-sm uppercase tracking-widest mb-1">
              Explore
            </p>
            <h2 className="text-3xl font-bold text-gray-900 dark:text-white">
              Shop by Category
            </h2>
          </div>
          <Link
            href="/products"
            className="text-sm font-medium text-orange-600 hover:text-orange-700"
          >
            View all →
          </Link>
        </div>
        <CategoryGrid categories={categories} />
      </section>

      <RecommendationStrip />

      {/* Featured Products */}
      <section className="py-16 px-4 max-w-7xl mx-auto">
        <div className="flex items-end justify-between mb-8">
          <div>
            <p className="text-orange-600 font-semibold text-sm uppercase tracking-widest mb-1">
              Curated
            </p>
            <h2 className="text-3xl font-bold text-gray-900 dark:text-white">
              Featured Products
            </h2>
          </div>
          <Link
            href="/products?is_featured=true"
            className="text-sm font-medium text-orange-600 hover:text-orange-700"
          >
            See more →
          </Link>
        </div>
        {featuredProducts.length > 0 ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {featuredProducts.map((product, i) => (
              <ProductCard
                key={product.id}
                product={product}
                priority={i < 4}
              />
            ))}
          </div>
        ) : (
          <div className="text-center py-12 text-gray-400">
            <p className="text-4xl mb-3">🛍️</p>
            <p className="text-sm">
              No featured products yet —{" "}
              <Link href="/products" className="text-orange-600">
                browse all products
              </Link>
            </p>
          </div>
        )}
      </section>

      {/* Value props */}
      <section className="py-16 bg-gray-50 dark:bg-gray-900">
        <div className="max-w-7xl mx-auto px-4 grid grid-cols-2 gap-8 md:grid-cols-4">
          {[
            {
              icon: "📦",
              title: "Live Inventory",
              desc: "Availability tracked per product variant",
            },
            {
              icon: "💵",
              title: "Working Checkout",
              desc: "Cash on delivery with stock reservation",
            },
            {
              icon: "✨",
              title: "Smart Discovery",
              desc: "Personalized and similar-product rankings",
            },
            {
              icon: "📊",
              title: "Behavior Analytics",
              desc: "Views, clicks, carts, and purchases improve ML",
            },
          ].map(({ icon, title, desc }) => (
            <div
              key={title}
              className="flex flex-col items-center text-center gap-3"
            >
              <div className="w-12 h-12 rounded-full bg-orange-100 dark:bg-orange-900/30 flex items-center justify-center text-xl">
                {icon}
              </div>
              <h3 className="font-semibold text-gray-900 dark:text-white text-sm">
                {title}
              </h3>
              <p className="text-xs text-gray-500 dark:text-gray-400">{desc}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
