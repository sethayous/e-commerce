"use client";

import { useEffect } from "react";
import Image from "next/image";
import Link from "next/link";
import { Minus, Plus, ShoppingBag, Trash2, X } from "lucide-react";
import { resolveMediaUrl } from "@/src/lib/api";
import { useCartStore } from "@/src/store/cart-store";

export function CartDrawer() {
  const {
    cart,
    isOpen,
    closeCart,
    removeItem,
    updateItem,
    fetchCart,
    removingItemIds,
  } = useCartStore();

  useEffect(() => {
    if (isOpen) void fetchCart();
  }, [fetchCart, isOpen]);

  if (!isOpen) return null;

  const items = cart?.items ?? [];
  const subtotal = Number(cart?.subtotal ?? 0);

  return (
    <>
      <button
        type="button"
        aria-label="Close cart overlay"
        className="fixed inset-0 z-40 bg-black/40 backdrop-blur-sm"
        onClick={closeCart}
      />

      <aside className="fixed right-0 top-0 z-50 flex h-full w-full max-w-md flex-col bg-white shadow-2xl dark:bg-gray-900">
        <div className="flex items-center justify-between border-b border-gray-100 p-4 dark:border-gray-800">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-5 w-5 text-brand-500" />
            <h2 className="font-semibold text-gray-900 dark:text-white">
              Your Cart
            </h2>
            {items.length > 0 && (
              <span className="rounded-full bg-brand-100 px-2 py-0.5 text-xs font-bold text-brand-700 dark:bg-brand-900 dark:text-brand-300">
                {items.reduce((total, item) => total + item.quantity, 0)}
              </span>
            )}
          </div>

          <button
            type="button"
            aria-label="Close cart"
            onClick={closeCart}
            className="rounded-full p-2 hover:bg-gray-100 dark:hover:bg-gray-800"
          >
            <X className="h-5 w-5 text-gray-500" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {items.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
              <ShoppingBag className="h-16 w-16 text-gray-200 dark:text-gray-700" />
              <p className="font-medium text-gray-500 dark:text-gray-400">
                Your cart is empty
              </p>
              <Link
                href="/products"
                onClick={closeCart}
                className="text-sm font-semibold text-brand-600 hover:text-brand-700"
              >
                Start shopping →
              </Link>
            </div>
          ) : (
            <div className="space-y-4">
              {items.map((item) => {
                const product = item.variant.product;
                const isRemoving = removingItemIds.has(item.id);

                return (
                  <div
                    key={item.id}
                    className="flex gap-3 rounded-xl bg-gray-50 p-3 dark:bg-gray-800"
                  >
                    <Link
                      href={`/products/${product.slug}`}
                      onClick={closeCart}
                      className="relative h-20 w-20 shrink-0 overflow-hidden rounded-lg bg-gray-200 dark:bg-gray-700"
                    >
                      <Image
                        src={resolveMediaUrl(product.primary_image)}
                        alt={product.name}
                        fill
                        sizes="80px"
                        className="object-cover"
                      />
                    </Link>

                    <div className="min-w-0 flex-1">
                      <Link
                        href={`/products/${product.slug}`}
                        onClick={closeCart}
                        className="line-clamp-2 text-sm font-semibold text-gray-900 hover:text-brand-600 dark:text-white"
                      >
                        {product.name}
                      </Link>

                      <p className="mt-0.5 truncate text-xs text-gray-500 dark:text-gray-400">
                        {item.variant.name}
                      </p>

                      <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                        ${Number(item.unit_price).toFixed(2)} each
                      </p>

                      <p className="text-sm font-bold text-brand-600">
                        ${Number(item.total_price).toFixed(2)}
                      </p>

                      <div className="mt-2 flex items-center gap-2">
                        <button
                          type="button"
                          aria-label={`Decrease quantity for ${product.name}`}
                          disabled={item.quantity <= 1 || isRemoving}
                          onClick={() => {
                            void updateItem(item.id, item.quantity - 1).catch(
                              () => undefined,
                            );
                          }}
                          className="rounded border border-gray-200 p-1 disabled:opacity-30 dark:border-gray-700"
                        >
                          <Minus className="h-3 w-3" />
                        </button>

                        <span className="min-w-5 text-center text-xs font-semibold">
                          {item.quantity}
                        </span>

                        <button
                          type="button"
                          aria-label={`Increase quantity for ${product.name}`}
                          disabled={item.quantity >= 100 || isRemoving}
                          onClick={() => {
                            void updateItem(item.id, item.quantity + 1).catch(
                              () => undefined,
                            );
                          }}
                          className="rounded border border-gray-200 p-1 disabled:opacity-30 dark:border-gray-700"
                        >
                          <Plus className="h-3 w-3" />
                        </button>
                      </div>
                    </div>

                    <button
                      type="button"
                      aria-label={`Remove ${product.name}`}
                      disabled={isRemoving}
                      onClick={() => {
                        void removeItem(item.id).catch(() => undefined);
                      }}
                      className="self-start p-1.5 text-gray-400 transition-colors hover:text-red-500 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {items.length > 0 && (
          <div className="space-y-3 border-t border-gray-100 p-4 dark:border-gray-800">
            <div className="flex justify-between text-sm">
              <span className="text-gray-600 dark:text-gray-400">Subtotal</span>
              <span className="font-bold text-gray-900 dark:text-white">
                ${subtotal.toFixed(2)}
              </span>
            </div>
            <p className="text-xs text-gray-400">
              Shipping and taxes are calculated by the backend at checkout.
            </p>
            <Link
              href="/checkout"
              onClick={closeCart}
              className="block w-full rounded-xl bg-brand-500 px-6 py-3.5 text-center font-bold text-white hover:bg-brand-600"
            >
              Checkout
            </Link>
          </div>
        )}
      </aside>
    </>
  );
}
