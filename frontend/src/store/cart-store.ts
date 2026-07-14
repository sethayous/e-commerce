"use client";

import { create } from "zustand";
import { api } from "@/src/lib/api";
import type { CartResponse } from "@/src/types/api";
import { ApiError } from "@/src/lib/api/client";

let cartFetchSequence = 0;
interface CartState {
  cart: CartResponse | null;
  isLoading: boolean;
  isOpen: boolean;
  removingItemIds: Set<string>;

  fetchCart: () => Promise<void>;
  addItem: (variantId: string, quantity?: number) => Promise<void>;
  updateItem: (itemId: string, quantity: number) => Promise<void>;
  removeItem: (itemId: string) => Promise<void>;
  applyCoupon: (code: string) => Promise<void>;
  removeCoupon: () => Promise<void>;
  clearCart: () => Promise<void>;
  clearCartState: () => void;
  openCart: () => void;
  closeCart: () => void;
}

export const useCartStore = create<CartState>()((set, get) => ({
  cart: null,
  isLoading: false,
  isOpen: false,
  removingItemIds: new Set(),

  fetchCart: async () => {
    const sequence = ++cartFetchSequence;

    set({ isLoading: true });

    try {
      const cart = await api.cart.get();

      if (sequence === cartFetchSequence) {
        set({ cart });
      }
    } finally {
      if (sequence === cartFetchSequence) {
        set({ isLoading: false });
      }
    }
  },

  addItem: async (variantId, quantity = 1) => {
    set({ isLoading: true });
    try {
      const cart = await api.cart.addItem(variantId, quantity);
      set({ cart, isOpen: true });
    } finally {
      set({ isLoading: false });
    }
  },

  updateItem: async (itemId, quantity) => {
    const cart = await api.cart.updateItem(itemId, quantity);
    set({ cart });
  },

  removeItem: async (itemId) => {
    const { cart: previous, removingItemIds } = get();

    if (!previous) {
      return;
    }

    if (removingItemIds.has(itemId)) {
      return;
    }

    if (!previous.items.some((item) => item.id === itemId)) {
      return;
    }

    set({
      removingItemIds: new Set([...removingItemIds, itemId]),
      cart: {
        ...previous,
        items: previous.items.filter((item) => item.id !== itemId),
      },
    });

    try {
      const cart = await api.cart.removeItem(itemId);
      set({ cart });

      void api.analytics
        .track("remove_from_cart", undefined, { cart_item_id: itemId }, true)
        .catch(() => undefined);
    } catch (error) {
      if (error instanceof ApiError && error.statusCode === 404) {
        const cart = await api.cart.get().catch(() => null);

        if (cart) {
          set({ cart });
        }

        return;
      }

      set({ cart: previous });
      throw error;
    } finally {
      const nextRemovingIds = new Set(get().removingItemIds);
      nextRemovingIds.delete(itemId);
      set({ removingItemIds: nextRemovingIds });
    }
  },

  applyCoupon: async (code) => {
    const cart = await api.cart.applyCoupon(code);
    set({ cart });
  },

  removeCoupon: async () => {
    const cart = await api.cart.removeCoupon();
    set({ cart });
  },

  clearCart: async () => {
    const previous = get().cart;
    set({ cart: null });
    try {
      await api.cart.clear();
    } catch (error) {
      set({ cart: previous });
      throw error;
    }
  },

  clearCartState: () => set({ cart: null, isOpen: false }),
  openCart: () => set({ isOpen: true }),
  closeCart: () => set({ isOpen: false }),
}));
