"use client";
import { create } from "zustand";
import { api } from "@/src/lib/api-client";
import type { CartResponse } from "@/src/types/api";

interface CartState {
  cart: CartResponse | null;
  isLoading: boolean;
  isOpen: boolean;
  fetchCart: () => Promise<void>;
  addItem: (
    productId: string,
    quantity?: number,
    variantId?: string,
  ) => Promise<void>;
  removeItem: (itemId: string) => Promise<void>;
  clearCart: () => Promise<void>;
  clearCartState: () => void; // local-only reset (called on logout)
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
      set({ cart, isLoading: false });
    } catch {
      set({ isLoading: false });
    }
  },

  addItem: async (productId, quantity = 1, variantId) => {
    set({ isLoading: true });
    try {
      await api.cart.addItem(productId, quantity, variantId);
      await get().fetchCart();
      set({ isOpen: true });
    } catch {
      set({ isLoading: false });
      throw new Error("Failed to add item to cart");
    }
  },

  removeItem: async (itemId) => {
    const prev = get().cart;
    if (prev)
      set({
        cart: { ...prev, items: prev.items.filter((i) => i.id !== itemId) },
      });
    try {
      await api.cart.removeItem(itemId);
    } catch {
      set({ cart: prev ?? null });
    }
  },

  clearCart: async () => {
    const prev = get().cart;
    set({ cart: null });
    try {
      await api.cart.clear();
    } catch {
      set({ cart: prev ?? null });
    }
  },

  // Called on logout — just wipes local state, no API call needed
  clearCartState: () => set({ cart: null, isOpen: false }),

  openCart: () => set({ isOpen: true }),
  closeCart: () => set({ isOpen: false }),
}));
