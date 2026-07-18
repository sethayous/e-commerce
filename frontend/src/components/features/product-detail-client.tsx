"use client";

import { useEffect, useMemo, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  ShoppingCart,
  Star,
  Truck,
  Shield,
  RotateCcw,
  Package,
  Minus,
  Plus,
  Store,
  Heart,
} from "lucide-react";
import toast from "react-hot-toast";
import { useCartStore } from "@/src/store/cart-store";
import { useIsAuthenticated, useUser } from "@/src/store/auth-store";
import { api, resolveMediaUrl } from "@/src/lib/api-client";
import type { ProductDetail, ProductVariant } from "@/src/types/api";
import { useWishlistToggle } from "@/src/hooks/use-wishlist";

interface Props {
  product: ProductDetail;
}

export function ProductDetailClient({ product }: Props) {
  const [selectedImageIndex, setSelectedImageIndex] = useState(0);
  const activeVariants = useMemo(
    () => product.variants.filter((variant) => variant.is_active),
    [product.variants],
  );
  const [selectedVariant, setSelectedVariant] = useState<ProductVariant | null>(
    activeVariants[0] ?? null,
  );
  const [quantity, setQuantity] = useState(1);
  const [isAdding, setIsAdding] = useState(false);

  const variantOptionGroups = useMemo(() => {
    const groups = new Map<string, string[]>();
    for (const variant of activeVariants) {
      for (const [attribute, rawValue] of Object.entries(variant.attributes ?? {})) {
        if (attribute.toLowerCase() === "option") continue;
        const value = String(rawValue);
        const values = groups.get(attribute) ?? [];
        if (!values.includes(value)) values.push(value);
        groups.set(attribute, values);
      }
    }
    return Array.from(groups, ([name, values]) => ({ name, values }));
  }, [activeVariants]);

  function variantAvailable(variant: ProductVariant): number {
    return Math.max(
      0,
      (variant.inventory?.quantity_on_hand ?? 0) -
        (variant.inventory?.quantity_reserved ?? 0),
    );
  }

  function selectVariantOption(attribute: string, value: string) {
    const desired = {
      ...(selectedVariant?.attributes ?? {}),
      [attribute]: value,
    };
    const exactMatch = activeVariants.find((variant) =>
      variantOptionGroups.every(
        (group) => String(variant.attributes?.[group.name] ?? "") ===
          String(desired[group.name] ?? ""),
      ),
    );
    const availableFallback = activeVariants.find(
      (variant) =>
        String(variant.attributes?.[attribute] ?? "") === value &&
        variantAvailable(variant) > 0,
    );
    const fallback = activeVariants.find(
      (variant) => String(variant.attributes?.[attribute] ?? "") === value,
    );
    setSelectedVariant(exactMatch ?? availableFallback ?? fallback ?? null);
    setQuantity(1);
  }

  const isAuthenticated = useIsAuthenticated();
  const user = useUser();
  const addItem = useCartStore((s) => s.addItem);
  const wishlist = useWishlistToggle(product.id);

  const images = useMemo(
    () => [...product.images].sort((a, b) => a.sort_order - b.sort_order),
    [product.images],
  );
  const activeImage = images[selectedImageIndex];

  const basePrice = parseFloat(product.base_price);
  const salePrice = product.sale_price ? parseFloat(product.sale_price) : null;
  const variantModifier = selectedVariant
    ? parseFloat(selectedVariant.price_modifier)
    : 0;
  const finalPrice = (salePrice ?? basePrice) + variantModifier;
  const isOnSale = salePrice !== null && salePrice < basePrice;
  const discount = isOnSale ? Math.round((1 - salePrice / basePrice) * 100) : 0;
  const rating = parseFloat(product.average_rating);

  // Track view event on mount
  useEffect(() => {
    void api.analytics
      .track("view", product.id, undefined, isAuthenticated)
      .catch(() => undefined);
  }, [isAuthenticated, product.id]);

  async function handleAddToCart() {
    if (!isAuthenticated) {
      toast.error("Please sign in to add items to your cart");
      return;
    }
    setIsAdding(true);
    try {
      if (!selectedVariant) throw new Error("Select an available option");
      await addItem(selectedVariant.id, quantity);
      void api.analytics
        .track(
          "add_to_cart",
          product.id,
          { variant_id: selectedVariant.id, quantity },
          true,
        )
        .catch(() => undefined);
      toast.success("Added to cart!");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Failed to add to cart");
    } finally {
      setIsAdding(false);
    }
  }

  async function handleWishlist() {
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
      toast.success(next ? "Saved to wishlist" : "Removed from wishlist");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Unable to update wishlist",
      );
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 lg:gap-16">
      {/* ── Image Gallery ────────────────────────────────────────── */}
      <div className="space-y-3">
        {/* Main image */}
        <div className="relative aspect-square rounded-2xl overflow-hidden bg-gray-50 dark:bg-gray-900 border border-gray-100 dark:border-gray-800">
          {activeImage ? (
            <Image
              src={resolveMediaUrl(activeImage.url)}
              alt={activeImage.alt_text ?? product.name}
              fill
              unoptimized
              sizes="(max-width: 1024px) 100vw, 50vw"
              className="object-cover"
              priority
            />
          ) : (
            <div className="absolute inset-0 flex items-center justify-center text-gray-300 dark:text-gray-700">
              <Package className="w-24 h-24" />
            </div>
          )}
          {isOnSale && (
            <span className="absolute top-4 left-4 bg-red-500 text-white text-sm font-bold px-2 py-1 rounded-lg">
              -{discount}% OFF
            </span>
          )}
        </div>

        {/* Thumbnails */}
        {images.length > 1 && (
          <div className="grid grid-cols-5 gap-2">
            {images.map((img, i) => (
              <button
                aria-label={`Image ${i + 1}`}
                key={img.id}
                onClick={() => setSelectedImageIndex(i)}
                className={`relative aspect-square rounded-lg overflow-hidden border-2 transition-all ${
                  i === selectedImageIndex
                    ? "border-brand-500 ring-2 ring-brand-200 dark:ring-brand-800"
                    : "border-transparent hover:border-gray-200 dark:hover:border-gray-700"
                }`}
              >
                <Image
                  src={resolveMediaUrl(img.url)}
                  alt={img.alt_text ?? ""}
                  fill
                  unoptimized
                  className="object-cover"
                  sizes="80px"
                />
              </button>
            ))}
          </div>
        )}
      </div>

      {/* ── Product Info ─────────────────────────────────────────── */}
      <div className="flex flex-col gap-5">
        {/* Name & rating */}
        <div>
          <h1 className="font-display text-3xl font-bold text-gray-900 dark:text-white leading-tight mb-2">
            {product.name}
          </h1>
          {product.review_count > 0 && (
            <div className="flex items-center gap-2">
              <div className="flex">
                {Array.from({ length: 5 }).map((_, i) => (
                  <Star
                    key={i}
                    className={`w-4 h-4 ${
                      i < Math.round(rating)
                        ? "fill-yellow-400 text-yellow-400"
                        : "text-gray-300 dark:text-gray-600"
                    }`}
                  />
                ))}
              </div>
              <span className="text-sm text-gray-500 dark:text-gray-400">
                {rating.toFixed(1)} ({product.review_count} reviews)
              </span>
            </div>
          )}
        </div>

        <Link
          href={`/stores/${encodeURIComponent(product.vendor.username)}`}
          className="group flex items-center justify-between rounded-xl border border-gray-200 bg-gray-50 px-4 py-3 transition-colors hover:border-brand-300 hover:bg-brand-50 dark:border-gray-700 dark:bg-gray-800/70 dark:hover:border-brand-700 dark:hover:bg-brand-950/30"
        >
          <div className="flex min-w-0 items-center gap-3">
            {product.vendor.avatar_url ? (
              <Image
                src={resolveMediaUrl(product.vendor.avatar_url)}
                alt={product.vendor.full_name}
                width={44}
                height={44}
                unoptimized
                className="h-11 w-11 rounded-full object-cover"
              />
            ) : (
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-brand-100 text-brand-700 dark:bg-brand-900/40 dark:text-brand-300">
                <Store className="h-5 w-5" />
              </span>
            )}
            <span className="min-w-0">
              <span className="block text-xs font-medium uppercase tracking-wide text-gray-400">
                Sold by
              </span>
              <span className="block truncate font-semibold text-gray-900 group-hover:text-brand-700 dark:text-white dark:group-hover:text-brand-300">
                {product.vendor.full_name}
              </span>
            </span>
          </div>
          <span className="shrink-0 text-sm font-semibold text-brand-600 dark:text-brand-400">
            Visit store →
          </span>
        </Link>

        {/* Price */}
        <div className="flex items-baseline gap-3">
          <span className="text-4xl font-bold text-gray-900 dark:text-white">
            ${finalPrice.toFixed(2)}
          </span>
          {isOnSale && (
            <span className="text-xl text-gray-400 line-through">
              ${basePrice.toFixed(2)}
            </span>
          )}
          {isOnSale && (
            <span className="text-sm font-semibold text-green-600 dark:text-green-400">
              Save ${(basePrice - salePrice).toFixed(2)}
            </span>
          )}
        </div>

        {/* Short description */}
        {product.short_description && (
          <p className="text-gray-600 dark:text-gray-400 leading-relaxed">
            {product.short_description}
          </p>
        )}

        {/* Variants */}
        {activeVariants.length > 0 && (
          <div className="space-y-4">
            {variantOptionGroups.length > 0 ? (
              variantOptionGroups.map((group) => (
                <div key={group.name}>
                  <p className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">
                    {group.name}: {" "}
                    <span className="font-normal text-gray-500 dark:text-gray-400">
                      {String(selectedVariant?.attributes?.[group.name] ?? "Select")}
                    </span>
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {group.values.map((value) => {
                      const selected =
                        String(selectedVariant?.attributes?.[group.name] ?? "") ===
                        value;
                      const available = activeVariants.some(
                        (variant) =>
                          String(variant.attributes?.[group.name] ?? "") === value &&
                          variantAvailable(variant) > 0,
                      );
                      return (
                        <button
                          type="button"
                          key={`${group.name}-${value}`}
                          onClick={() => selectVariantOption(group.name, value)}
                          disabled={!available}
                          className={`rounded-lg border px-4 py-2 text-sm font-medium transition-all ${
                            selected
                              ? "border-brand-500 bg-brand-50 text-brand-700 ring-1 ring-brand-500 dark:bg-brand-950 dark:text-brand-300"
                              : "border-gray-200 text-gray-700 hover:border-brand-300 dark:border-gray-700 dark:text-gray-300 dark:hover:border-brand-700"
                          } ${!available ? "cursor-not-allowed opacity-35" : ""}`}
                        >
                          {value}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))
            ) : (
              <div>
                <p className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">
                  Options
                </p>
                <div className="flex flex-wrap gap-2">
                  {activeVariants.map((variant) => {
                    const available = variantAvailable(variant);
                    return (
                      <button
                        type="button"
                        key={variant.id}
                        onClick={() => {
                          setSelectedVariant(variant);
                          setQuantity(1);
                        }}
                        disabled={available === 0}
                        className={`rounded-lg border px-4 py-2 text-sm font-medium transition-all ${
                          selectedVariant?.id === variant.id
                            ? "border-brand-500 bg-brand-50 text-brand-700 dark:bg-brand-950 dark:text-brand-300"
                            : "border-gray-200 text-gray-700 dark:border-gray-700 dark:text-gray-300"
                        } ${available === 0 ? "cursor-not-allowed opacity-40" : ""}`}
                      >
                        {variant.name}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {selectedVariant && (
              <div className="rounded-xl bg-gray-50 px-4 py-3 text-sm dark:bg-gray-800/70">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-gray-800 dark:text-gray-200">
                    Selected: {selectedVariant.name}
                  </span>
                  <span
                    className={
                      variantAvailable(selectedVariant) > 0
                        ? "text-green-600 dark:text-green-400"
                        : "text-red-600 dark:text-red-400"
                    }
                  >
                    {variantAvailable(selectedVariant) > 0
                      ? `${variantAvailable(selectedVariant)} available`
                      : "Out of stock"}
                  </span>
                </div>
                <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                  Variant SKU: {selectedVariant.sku}
                </p>
              </div>
            )}
          </div>
        )}

        {/* Quantity + Add to Cart */}
        <div className="flex gap-3">
          {/* Quantity picker */}
          <div className="flex items-center rounded-xl border border-gray-200 dark:border-gray-700 overflow-hidden">
            <button
              aria-label="Decrease quantity"
              onClick={() => setQuantity(Math.max(1, quantity - 1))}
              className="w-11 h-11 flex items-center justify-center hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors text-gray-600 dark:text-gray-400"
            >
              <Minus className="w-4 h-4" />
            </button>
            <span className="w-12 text-center text-sm font-semibold text-gray-900 dark:text-white">
              {quantity}
            </span>
            <button
              aria-label="Increase quantity"
              onClick={() =>
                setQuantity(
                  Math.min(
                    100,
                    Math.max(
                      1,
                      (selectedVariant?.inventory?.quantity_on_hand ?? 0) -
                        (selectedVariant?.inventory?.quantity_reserved ?? 0),
                    ),
                    quantity + 1,
                  ),
                )
              }
              className="w-11 h-11 flex items-center justify-center hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors text-gray-600 dark:text-gray-400"
            >
              <Plus className="w-4 h-4" />
            </button>
          </div>

          {/* Add to cart button */}
          <button
            onClick={handleAddToCart}
            disabled={
              isAdding ||
              !selectedVariant ||
              (selectedVariant.inventory?.quantity_on_hand ?? 0) -
                (selectedVariant.inventory?.quantity_reserved ?? 0) < quantity
            }
            className="flex-1 flex items-center justify-center gap-2 bg-brand-500 hover:bg-brand-600 disabled:bg-brand-300 text-white font-semibold py-3 px-6 rounded-xl transition-colors shadow-sm shadow-brand-200 dark:shadow-none"
          >
            <ShoppingCart className="w-5 h-5" />
            {isAdding ? "Adding…" : "Add to Cart"}
          </button>

          {(!isAuthenticated || user?.role === "customer") && (
            <button
              type="button"
              onClick={() => void handleWishlist()}
              disabled={wishlist.isUpdating}
              aria-label={
                wishlist.isWishlisted
                  ? "Remove from wishlist"
                  : "Save to wishlist"
              }
              className={`flex items-center justify-center gap-2 rounded-xl border px-4 font-semibold transition-colors disabled:opacity-60 ${
                wishlist.isWishlisted
                  ? "border-red-200 bg-red-50 text-red-600 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300"
                  : "border-gray-200 text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-gray-800"
              }`}
            >
              <Heart
                className={`h-5 w-5 ${wishlist.isWishlisted ? "fill-current" : ""}`}
              />
              <span className="hidden xl:inline">
                {wishlist.isWishlisted ? "Saved" : "Save"}
              </span>
            </button>
          )}
        </div>

        {/* SKU */}
        <p className="text-xs text-gray-400 dark:text-gray-500">
          SKU: {product.sku}
        </p>

        {/* Trust badges */}
        <div className="border-t border-gray-100 dark:border-gray-800 pt-5 grid grid-cols-3 gap-4">
          {TRUST_BADGES.map(({ icon: Icon, title, desc }) => (
            <div
              key={title}
              className="flex flex-col items-center text-center gap-1.5"
            >
              <div className="w-9 h-9 rounded-full bg-brand-50 dark:bg-brand-950 flex items-center justify-center">
                <Icon className="w-4 h-4 text-brand-600 dark:text-brand-400" />
              </div>
              <p className="text-xs font-semibold text-gray-800 dark:text-gray-200">
                {title}
              </p>
              <p className="text-xs text-gray-500 dark:text-gray-400 leading-tight">
                {desc}
              </p>
            </div>
          ))}
        </div>

        {/* Full description */}
        {product.description && (
          <div className="border-t border-gray-100 dark:border-gray-800 pt-5">
            <h3 className="font-semibold text-gray-900 dark:text-white mb-2">
              Description
            </h3>
            <p className="whitespace-pre-line text-sm text-gray-600 dark:text-gray-400 leading-relaxed">
              {product.description}
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

const TRUST_BADGES = [
  { icon: Truck, title: "Free Shipping", desc: "On orders over $50" },
  { icon: RotateCcw, title: "30-Day Returns", desc: "Hassle-free policy" },
  { icon: Shield, title: "Secure Checkout", desc: "SSL encrypted" },
];
