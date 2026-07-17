"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ShoppingCart, Star, Heart } from "lucide-react";
import toast from "react-hot-toast";
import { useCartStore } from "@/src/store/cart-store";
import { useIsAuthenticated, useUser } from "@/src/store/auth-store";
import { api, resolveMediaUrl } from "@/src/lib/api";
import type { ProductListItem } from "@/src/types/api";
import { useWishlistToggle } from "@/src/hooks/use-wishlist";

interface ProductCardProps {
  product: ProductListItem;
  priority?: boolean;
}

export function ProductCard({ product, priority = false }: ProductCardProps) {
  const [isAdding, setIsAdding] = useState(false);
  const addItem = useCartStore((s) => s.addItem);
  const isAuthenticated = useIsAuthenticated();
  const user = useUser();
  const wishlist = useWishlistToggle(product.id);
  const router = useRouter();

  const price = parseFloat(product.sale_price ?? product.base_price);
  const basePrice = parseFloat(product.base_price);
  const isOnSale = !!product.sale_price && price < basePrice;
  const discount = isOnSale ? Math.round((1 - price / basePrice) * 100) : 0;
  const rating = parseFloat(product.average_rating);

  async function handleAddToCart(e: React.MouseEvent) {
    e.preventDefault();
    if (!isAuthenticated) {
      toast.error("Please sign in to add items to your cart");
      return;
    }
    setIsAdding(true);
    try {
      const detail = await api.products.getBySlug(product.slug);
      const availableVariants = detail.variants.filter((variant) => {
        if (!variant.is_active) return false;
        const inventory = variant.inventory;
        return (
          (inventory?.quantity_on_hand ?? 0) -
            (inventory?.quantity_reserved ?? 0) >
          0
        );
      });
      if (availableVariants.length !== 1) {
        router.push(`/products/${product.slug}`);
        toast("Choose an option on the product page");
        return;
      }
      await addItem(availableVariants[0].id, 1);
      void api.analytics
        .track(
          "add_to_cart",
          product.id,
          { variant_id: availableVariants[0].id, quantity: 1 },
          true,
        )
        .catch(() => undefined);
      toast.success(`${product.name} added to cart`);
    } catch {
      toast.error("Could not add item. Try again.");
    } finally {
      setIsAdding(false);
    }
  }

  async function handleWishlist(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!isAuthenticated) {
      toast.error("Please sign in to save items to your wishlist");
      return;
    }
    if (user?.role !== "customer") {
      toast.error("Wishlists are available to customer accounts");
      return;
    }

    const next = !wishlist.isWishlisted;
    try {
      await wishlist.toggle();
      if (next) {
        void api.analytics
          .track("wishlist", product.id, undefined, true)
          .catch(() => undefined);
      }
      toast.success(next ? "Added to wishlist" : "Removed from wishlist");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Unable to update wishlist",
      );
    }
  }

  return (
    <Link
      href={`/products/${product.slug}`}
      onClick={() => {
        void api.analytics
          .track("click", product.id, { source: "product_card" }, isAuthenticated)
          .catch(() => undefined);
      }}
      className="group relative flex flex-col rounded-xl overflow-hidden bg-white dark:bg-gray-900 border border-gray-100 dark:border-gray-800 hover:shadow-lg hover:-translate-y-0.5 transition-all duration-200"
    >
      {/* Image */}
      <div className="relative aspect-square overflow-hidden bg-gray-50 dark:bg-gray-800">
        {product.primary_image ? (
          <Image
            src={resolveMediaUrl(product.primary_image)}
            alt={product.name}
            fill
            unoptimized
            sizes="(max-width:640px) 50vw,(max-width:1024px) 33vw,25vw"
            className="object-cover group-hover:scale-105 transition-transform duration-300"
            priority={priority}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center text-gray-300 dark:text-gray-700">
            <span className="text-5xl">🛍️</span>
          </div>
        )}
        {isOnSale && (
          <span className="absolute top-2 left-2 bg-red-500 text-white text-xs font-bold px-1.5 py-0.5 rounded">
            -{discount}%
          </span>
        )}
        {product.is_featured && !isOnSale && (
          <span className="absolute top-2 left-2 bg-orange-500 text-white text-xs font-bold px-1.5 py-0.5 rounded">
            Featured
          </span>
        )}
        {/* Wishlist */}
        {(!isAuthenticated || user?.role === "customer") && (
          <button
            onClick={(event) => void handleWishlist(event)}
            disabled={wishlist.isUpdating}
            className="absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-full bg-white shadow transition-all hover:scale-105 disabled:opacity-60 sm:opacity-0 sm:group-hover:opacity-100 dark:bg-gray-800"
            aria-label={
              wishlist.isWishlisted
                ? `Remove ${product.name} from wishlist`
                : `Add ${product.name} to wishlist`
            }
          >
            <Heart
              className={`w-4 h-4 transition-colors ${wishlist.isWishlisted ? "fill-red-500 text-red-500" : "text-gray-400"}`}
            />
          </button>
        )}
        {/* Quick add */}
        <div className="absolute inset-x-0 bottom-0 p-2 translate-y-full group-hover:translate-y-0 transition-transform duration-200">
          <button
            onClick={handleAddToCart}
            disabled={isAdding}
            className="w-full flex items-center justify-center gap-2 bg-gray-900 dark:bg-white text-white dark:text-gray-900 text-sm font-semibold py-2 px-4 rounded-lg hover:bg-orange-600 dark:hover:bg-orange-100 transition-colors disabled:opacity-60"
          >
            <ShoppingCart className="w-4 h-4" />
            {isAdding ? "Adding…" : "Add to Cart"}
          </button>
        </div>
      </div>

      {/* Info */}
      <div className="flex flex-col flex-1 p-3 gap-1">
        <h3 className="text-sm font-medium text-gray-900 dark:text-gray-100 line-clamp-2 leading-snug">
          {product.name}
        </h3>
        {product.review_count > 0 && (
          <div className="flex items-center gap-1">
            <Star className="w-3 h-3 fill-yellow-400 text-yellow-400" />
            <span className="text-xs text-gray-500">
              {rating.toFixed(1)} ({product.review_count})
            </span>
          </div>
        )}
        <div className="flex items-baseline gap-2 mt-auto pt-1">
          <span className="font-bold text-gray-900 dark:text-white">
            ${price.toFixed(2)}
          </span>
          {isOnSale && (
            <span className="text-xs text-gray-400 line-through">
              ${basePrice.toFixed(2)}
            </span>
          )}
        </div>
      </div>
    </Link>
  );
}
