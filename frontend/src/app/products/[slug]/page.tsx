import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/src/lib/api";
import { ProductDetailClient } from "@/src/components/features/product-detail-client";
import { ProductReviews } from "@/src/components/features/product-reviews";
import { RecommendationStrip } from "@/src/components/features/recommendation-strip";

interface Props {
  params: Promise<{ slug: string }>;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  try {
    const product = await api.products.getBySlug(slug);
    return {
      title: `${product.name} – PhsarKhmer`,
      description: product.short_description ?? product.description ?? "",
    };
  } catch {
    return { title: "Product Not Found" };
  }
}

export default async function ProductDetailPage({ params }: Props) {
  const { slug } = await params;
  let product;
  try {
    product = await api.products.getBySlug(slug);
  } catch {
    notFound();
  }

  return (
    <main className="max-w-7xl mx-auto px-4 py-8">
      <nav className="text-sm text-gray-500 mb-6 flex items-center gap-2">
        <Link href="/" className="hover:text-orange-600">
          Home
        </Link>
        <span>/</span>
        <Link href="/products" className="hover:text-orange-600">
          Products
        </Link>
        <span>/</span>
        <span className="text-gray-900 dark:text-white">{product.name}</span>
      </nav>
      <ProductDetailClient product={product} />
      <ProductReviews productId={product.id} />
      <RecommendationStrip productId={product.id} />
    </main>
  );
}
