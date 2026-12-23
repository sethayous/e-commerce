"use client";

import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { api } from "@/src/lib/api";
import {
  ApiError,
  clearAuthTokens,
  getAccessToken,
  refreshAccessToken,
} from "@/src/lib/api/client";
import type {
  LoginRequest,
  ProfileUpdateRequest,
  RegisterRequest,
  UserResponse,
} from "@/src/types/api";

interface AuthState {
  user: UserResponse | null;
  isLoading: boolean;
  error: string | null;
  _hasHydrated: boolean;
  setHasHydrated: (value: boolean) => void;
  login: (payload: LoginRequest) => Promise<void>;
  register: (payload: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  fetchMe: () => Promise<void>;
  updateProfile: (payload: ProfileUpdateRequest) => Promise<UserResponse>;
  clearError: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      isLoading: false,
      error: null,
      _hasHydrated: false,

      setHasHydrated: (value) => set({ _hasHydrated: value }),

      login: async (payload) => {
        set({ isLoading: true, error: null });
        try {
          await api.auth.login(payload);
          const user = await api.auth.me();
          set({ user, isLoading: false });
          try {
            const { useCartStore } = await import("@/src/store/cart-store");
            await useCartStore.getState().fetchCart();
          } catch {
            // Cart failures must not invalidate a successful login.
          }
        } catch (error) {
          const message =
            error instanceof Error ? error.message : "Unable to sign in";
          set({ user: null, isLoading: false, error: message });
          throw error;
        }
      },

      register: async (payload) => {
        set({ isLoading: true, error: null });
        try {
          await api.auth.register(payload);
          await get().login({ email: payload.email, password: payload.password });
        } catch (error) {
          const message =
            error instanceof Error ? error.message : "Unable to register";
          set({ isLoading: false, error: message });
          throw error;
        }
      },

      logout: async () => {
        set({ isLoading: true });
        try {
          await api.auth.logout();
        } catch {
          // Local logout must still succeed when the API is temporarily unavailable.
        } finally {
          clearAuthTokens();
          try {
            const { useCartStore } = await import("@/src/store/cart-store");
            useCartStore.getState().clearCartState();
          } catch {
            // The auth state can still be cleared if the cart chunk fails.
          }
          set({ user: null, isLoading: false, error: null });
        }
      },

      fetchMe: async () => {
        try {
          // Access tokens are memory-only, so a full reload restores them from
          // the HttpOnly refresh cookie before fetching the current account.
          if (!getAccessToken()) {
            await refreshAccessToken();
          }
          const user = await api.auth.me();
          set({ user, error: null });
        } catch (error) {
          // A temporary network/proxy failure during a hard refresh must not
          // destroy a valid local session. Clear credentials only when the
          // API explicitly rejects authentication.
          if (
            error instanceof ApiError &&
            (error.statusCode === 401 || error.statusCode === 403)
          ) {
            clearAuthTokens();
            set({ user: null });
          }
        }
      },

      updateProfile: async (payload) => {
        const user = await api.users.updateProfile(payload);
        set({ user });
        return user;
      },

      clearError: () => set({ error: null }),
    }),
    {
      name: "auth-store",
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ user: state.user }),
      onRehydrateStorage: () => (state) => {
        state?.setHasHydrated(true);
        if (state?.user) {
          void state.fetchMe();
        }
      },
    },
  ),
);

export const useUser = () => useAuthStore((state) => state.user);
export const useIsAuthenticated = () =>
  useAuthStore((state) => state.user !== null);
export const useHasHydrated = () =>
  useAuthStore((state) => state._hasHydrated);
export const useIsAdmin = () =>
  useAuthStore(
    (state) =>
      state.user?.role === "admin" || state.user?.role === "super_admin",
  );
export const useIsVendor = () =>
  useAuthStore((state) => state.user?.role === "vendor");
