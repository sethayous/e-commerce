"use client";
import { useState } from "react";
import { ShoppingCart, Minus, Plus } from "lucide-react";
import toast from "react-hot-toast";
import { useCartStore } from "@/src/store/cart-store";
import { useIsAuthenticated } from "@/src/store/auth-store";
import type { ProductDetail } from "@/src/types/api";

export function AddToCartSection({ product }: { product: ProductDetail }) {
  const [qty, setQty] = useState(1);
  const [loading, setLoading] = useState(false);
  const addItem = useCartStore((s) => s.addItem);
  const isAuthenticated = useIsAuthenticated();

  async function handleAdd() {
    if (!isAuthenticated) {
      toast.error("Sign in to add to cart");
      return;
    }
    setLoading(true);
    try {
      await addItem(product.id, qty);
      toast.success(`${product.name} added to cart`);
    } catch {
      toast.error("Could not add item");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
          Quantity
        </span>
        <div className="flex items-center border border-gray-200 dark:border-gray-700 rounded-full">
          <button
            aria-label="Decrease quantity"
            onClick={() => setQty((q) => Math.max(1, q - 1))}
            className="w-9 h-9 flex items-center justify-center text-gray-500 hover:text-brand-600 disabled:opacity-30"
            disabled={qty <= 1}
          >
            <Minus className="w-3.5 h-3.5" />
          </button>
          <span className="w-8 text-center text-sm font-semibold">{qty}</span>
          <button
            aria-label="Increase quantity"
            onClick={() => setQty((q) => Math.min(99, q + 1))}
            className="w-9 h-9 flex items-center justify-center text-gray-500 hover:text-brand-600"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
      <button
        onClick={handleAdd}
        disabled={loading}
        className="flex items-center justify-center gap-2 w-full bg-brand-500 hover:bg-brand-600 disabled:opacity-60 text-white font-semibold py-3.5 px-8 rounded-xl transition-colors"
      >
        <ShoppingCart className="w-5 h-5" />
        {loading ? "Adding…" : "Add to Cart"}
      </button>
    </div>
  );
}
