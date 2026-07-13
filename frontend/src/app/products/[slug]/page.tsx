import type { Metadata } from "next";
import { notFound } from "next/navigation";
import Image from "next/image";
import { api } from "@/src/lib/api-client";
import { AddToCartSection } from "@/src/components/features/add-to-cart-section";
import { StarRating } from "@/src/components/ui/star-rating";

interface Props {
  params: Promise<{ slug: string }>;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  try {
    const p = await api.products.get(slug);
    return {
      title: `${p.name} – PhsarKhmer`,
      description: p.short_description ?? "",
    };
  } catch {
    return { title: "Product Not Found" };
  }
}

export default async function ProductDetailPage({ params }: Props) {
  const { slug } = await params;
  let product;
  try {
    product = await api.products.get(slug);
  } catch {
    notFound();
  }

  const primaryImage =
    product.images.find((i: any) => i.is_primary) ?? product.images[0];
  const price = parseFloat(product.sale_price ?? product.base_price);
  const basePrice = parseFloat(product.base_price);
  const isOnSale = !!product.sale_price && price < basePrice;
  const discount = isOnSale ? Math.round((1 - price / basePrice) * 100) : 0;

  return (
    <main className="max-w-7xl mx-auto px-4 py-8">
      <nav className="text-sm text-gray-500 mb-6 flex items-center gap-2">
        <a href="/" className="hover:text-brand-600">
          Home
        </a>
        <span>/</span>
        <a href="/products" className="hover:text-brand-600">
          Products
        </a>
        <span>/</span>
        <span className="text-gray-900 dark:text-white">{product.name}</span>
      </nav>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-10">
        <div className="relative aspect-square rounded-2xl overflow-hidden bg-gray-50 dark:bg-gray-800">
          {primaryImage ? (
            <Image
              src={primaryImage.url}
              alt={primaryImage.alt_text ?? product.name}
              fill
              unoptimized
              priority
              sizes="(max-width:1024px) 100vw, 50vw"
              className="object-cover"
            />
          ) : (
            <div className="absolute inset-0 flex items-center justify-center text-8xl text-gray-200">
              🛍️
            </div>
          )}
          {isOnSale && (
            <span className="absolute top-4 left-4 bg-red-500 text-white text-sm font-bold px-2 py-1 rounded-lg">
              -{discount}% OFF
            </span>
          )}
        </div>

        <div className="flex flex-col gap-5">
          <div>
            <h1 className="font-display text-3xl font-bold text-gray-900 dark:text-white">
              {product.name}
            </h1>
            {product.review_count > 0 && (
              <div className="flex items-center gap-2 mt-2">
                <StarRating rating={parseFloat(product.average_rating)} />
                <span className="text-sm text-gray-500">
                  {parseFloat(product.average_rating).toFixed(1)} (
                  {product.review_count} reviews)
                </span>
              </div>
            )}
          </div>
          <div className="flex items-baseline gap-3">
            <span className="text-4xl font-bold text-gray-900 dark:text-white">
              ${price.toFixed(2)}
            </span>
            {isOnSale && (
              <span className="text-xl text-gray-400 line-through">
                ${basePrice.toFixed(2)}
              </span>
            )}
          </div>
          {product.short_description && (
            <p className="text-gray-600 dark:text-gray-400">
              {product.short_description}
            </p>
          )}
          <p className="text-xs text-gray-400">SKU: {product.sku}</p>
          <AddToCartSection product={product} />
          {product.description && (
            <div className="border-t border-gray-100 dark:border-gray-800 pt-5">
              <h2 className="font-semibold mb-3">Description</h2>
              <p className="text-sm text-gray-600 dark:text-gray-400">
                {product.description}
              </p>
            </div>
          )}
          <div className="border-t border-gray-100 dark:border-gray-800 pt-5 grid grid-cols-3 gap-3">
            {[
              { icon: "🚚", text: "Free shipping over $50" },
              { icon: "↩️", text: "30-day returns" },
              { icon: "🔒", text: "Secure checkout" },
            ].map(({ icon, text }) => (
              <div
                key={text}
                className="flex flex-col items-center text-center gap-1 p-3 rounded-lg bg-gray-50 dark:bg-gray-800"
              >
                <span className="text-xl">{icon}</span>
                <span className="text-xs text-gray-500">{text}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </main>
  );
}
