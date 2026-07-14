"use client";

import { create } from "zustand";
import { api } from "@/src/lib/api";
import type { CartResponse } from "@/src/types/api";

interface CartState {
  cart: CartResponse | null;
  isLoading: boolean;
  isOpen: boolean;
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

  fetchCart: async () => {
    set({ isLoading: true });
    try {
      const cart = await api.cart.get();
      set({ cart });
    } finally {
      set({ isLoading: false });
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
    const previous = get().cart;
    if (previous) {
      set({
        cart: {
          ...previous,
          items: previous.items.filter((item) => item.id !== itemId),
        },
      });
    }
    try {
      const cart = await api.cart.removeItem(itemId);
      set({ cart });
      void api.analytics
        .track("remove_from_cart", undefined, { cart_item_id: itemId }, true)
        .catch(() => undefined);
    } catch (error) {
      set({ cart: previous });
      throw error;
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
