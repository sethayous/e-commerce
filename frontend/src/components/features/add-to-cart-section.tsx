"use client";

import { useMemo, useState } from "react";
import { Minus, Plus, ShoppingCart } from "lucide-react";
import toast from "react-hot-toast";
import { useCartStore } from "@/src/store/cart-store";
import { useIsAuthenticated } from "@/src/store/auth-store";
import type { ProductDetail } from "@/src/types/api";

export function AddToCartSection({ product }: { product: ProductDetail }) {
  const availableVariants = useMemo(
    () =>
      product.variants.filter((variant) => {
        const inventory = variant.inventory;
        return (
          variant.is_active &&
          (inventory?.quantity_on_hand ?? 0) -
            (inventory?.quantity_reserved ?? 0) >
            0
        );
      }),
    [product.variants],
  );
  const [variantId, setVariantId] = useState(availableVariants[0]?.id ?? "");
  const [quantity, setQuantity] = useState(1);
  const [loading, setLoading] = useState(false);
  const addItem = useCartStore((state) => state.addItem);
  const isAuthenticated = useIsAuthenticated();

  async function handleAdd() {
    if (!isAuthenticated) {
      toast.error("Sign in to add to cart");
      return;
    }
    if (!variantId) {
      toast.error("No variant is currently available");
      return;
    }
    setLoading(true);
    try {
      await addItem(variantId, quantity);
      toast.success(`${product.name} added to cart`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not add item");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      {availableVariants.length > 1 && (
        <select
          aria-label="Product option"
          value={variantId}
          onChange={(event) => setVariantId(event.target.value)}
          className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2.5 text-sm dark:border-gray-700 dark:bg-gray-900"
        >
          {availableVariants.map((variant) => (
            <option key={variant.id} value={variant.id}>
              {variant.name}
            </option>
          ))}
        </select>
      )}
      <div className="flex items-center gap-3">
        <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
          Quantity
        </span>
        <div className="flex items-center rounded-full border border-gray-200 dark:border-gray-700">
          <button
            type="button"
            aria-label="Decrease quantity"
            onClick={() => setQuantity((value) => Math.max(1, value - 1))}
            className="flex h-9 w-9 items-center justify-center text-gray-500 disabled:opacity-30"
            disabled={quantity <= 1}
          >
            <Minus className="h-3.5 w-3.5" />
          </button>
          <span className="w-8 text-center text-sm font-semibold">{quantity}</span>
          <button
            type="button"
            aria-label="Increase quantity"
            onClick={() => setQuantity((value) => Math.min(100, value + 1))}
            className="flex h-9 w-9 items-center justify-center text-gray-500"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
      <button
        type="button"
        onClick={handleAdd}
        disabled={loading || !variantId}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 px-8 py-3.5 font-semibold text-white transition-colors hover:bg-brand-600 disabled:opacity-60"
      >
        <ShoppingCart className="h-5 w-5" />
        {loading ? "Adding…" : "Add to Cart"}
      </button>
    </div>
  );
}
