"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Heart, Package, ShoppingCart, Store, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import {
  removeWishlistItemFromCaches,
  useWishlistItems,
} from "@/src/hooks/use-wishlist";
import { api, resolveMediaUrl } from "@/src/lib/api";
import { useCartStore } from "@/src/store/cart-store";
import {
  useHasHydrated,
  useIsAuthenticated,
  useUser,
} from "@/src/store/auth-store";

export default function WishlistPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const hasHydrated = useHasHydrated();
  const isAuthenticated = useIsAuthenticated();
  const user = useUser();
  const customerId = user?.role === "customer" ? user.id : null;
  const addItem = useCartStore((state) => state.addItem);
  const wishlist = useWishlistItems();
  const [busyProductId, setBusyProductId] = useState<string | null>(null);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace("/auth/login?next=/dashboard/wishlist");
      return;
    }
    if (user?.role !== "customer") router.replace("/");
  }, [hasHydrated, isAuthenticated, router, user?.role]);

  if (!hasHydrated || !isAuthenticated || !customerId) return null;
  const activeCustomerId = customerId;

  async function remove(productId: string) {
    setBusyProductId(productId);
    try {
      await api.wishlist.remove(productId);
      removeWishlistItemFromCaches(queryClient, activeCustomerId, productId);
      toast.success("Removed from wishlist");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to remove item");
    } finally {
      setBusyProductId(null);
    }
  }

  async function moveToCart(productId: string, slug: string) {
    setBusyProductId(productId);
    try {
      const detail = await api.products.getBySlug(slug);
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
        router.push(`/products/${slug}`);
        toast("Choose an available option on the product page");
        return;
      }

      await addItem(availableVariants[0].id, 1);
      await api.wishlist.remove(productId);
      removeWishlistItemFromCaches(queryClient, activeCustomerId, productId);
      toast.success("Moved to cart");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to move item");
    } finally {
      setBusyProductId(null);
    }
  }

  const items = wishlist.data?.items ?? [];

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-8 flex items-start justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-gray-900 dark:text-white">
            <Heart className="h-6 w-6 fill-red-500 text-red-500" />
            My Wishlist
          </h1>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            Save products and return when you are ready to buy.
          </p>
        </div>
        <Link
          href="/products"
          className="rounded-xl border border-gray-200 px-4 py-2 text-sm font-semibold text-gray-700 transition-colors hover:bg-gray-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800"
        >
          Browse products
        </Link>
      </div>

      {wishlist.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {Array.from({ length: 4 }).map((_, index) => (
            <div
              key={index}
              className="h-44 animate-pulse rounded-2xl bg-gray-100 dark:bg-gray-800"
            />
          ))}
        </div>
      ) : wishlist.isError ? (
        <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">
          Unable to load your wishlist. Please try again.
        </div>
      ) : items.length === 0 ? (
        <div className="flex flex-col items-center rounded-2xl border border-gray-100 bg-white px-6 py-16 text-center dark:border-gray-800 dark:bg-gray-900">
          <Heart className="h-14 w-14 text-gray-200 dark:text-gray-700" />
          <h2 className="mt-4 font-semibold text-gray-900 dark:text-white">
            Your wishlist is empty
          </h2>
          <p className="mt-1 max-w-sm text-sm text-gray-500 dark:text-gray-400">
            Tap the heart on a product to save it here for later.
          </p>
          <Link
            href="/products"
            className="mt-5 rounded-xl bg-orange-500 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-orange-600"
          >
            Discover products
          </Link>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {items.map(({ product, created_at: createdAt }) => {
            const price = Number(product.sale_price ?? product.base_price);
            const basePrice = Number(product.base_price);
            const busy = busyProductId === product.id;

            return (
              <article
                key={product.id}
                className="overflow-hidden rounded-2xl border border-gray-100 bg-white dark:border-gray-800 dark:bg-gray-900"
              >
                <div className="flex gap-4 p-4">
                  <Link
                    href={`/products/${product.slug}`}
                    className="relative h-28 w-28 shrink-0 overflow-hidden rounded-xl bg-gray-100 dark:bg-gray-800"
                  >
                    <Image
                      src={resolveMediaUrl(product.primary_image)}
                      alt={product.name}
                      fill
                      unoptimized
                      sizes="112px"
                      className="object-cover"
                    />
                  </Link>

                  <div className="min-w-0 flex-1">
                    <Link
                      href={`/products/${product.slug}`}
                      className="line-clamp-2 font-semibold text-gray-900 hover:text-orange-600 dark:text-white"
                    >
                      {product.name}
                    </Link>
                    <Link
                      href={`/stores/${encodeURIComponent(product.vendor.username)}`}
                      className="mt-1 flex items-center gap-1 text-xs text-gray-500 hover:text-orange-600 dark:text-gray-400"
                    >
                      <Store className="h-3 w-3" />
                      {product.vendor.full_name}
                    </Link>
                    <div className="mt-3 flex items-baseline gap-2">
                      <span className="font-bold text-gray-900 dark:text-white">
                        ${price.toFixed(2)}
                      </span>
                      {product.sale_price && price < basePrice && (
                        <span className="text-xs text-gray-400 line-through">
                          ${basePrice.toFixed(2)}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-[11px] text-gray-400">
                      Saved {new Date(createdAt).toLocaleDateString()}
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-[1fr_auto] gap-2 border-t border-gray-100 p-3 dark:border-gray-800">
                  <button
                    type="button"
                    onClick={() => void moveToCart(product.id, product.slug)}
                    disabled={busy || !product.is_active}
                    className="flex items-center justify-center gap-2 rounded-xl bg-orange-500 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-orange-600 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {product.is_active ? (
                      <>
                        <ShoppingCart className="h-4 w-4" />
                        {busy ? "Working…" : "Move to cart"}
                      </>
                    ) : (
                      <>
                        <Package className="h-4 w-4" />
                        Unavailable
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => void remove(product.id)}
                    disabled={busy}
                    aria-label={`Remove ${product.name} from wishlist`}
                    className="flex h-10 w-10 items-center justify-center rounded-xl border border-gray-200 text-gray-500 transition-colors hover:border-red-200 hover:bg-red-50 hover:text-red-600 disabled:opacity-50 dark:border-gray-700 dark:hover:border-red-900 dark:hover:bg-red-950/30"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
