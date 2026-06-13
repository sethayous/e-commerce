"use client";
import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import {
  api,
  setTokens,
  clearTokens,
  hydrateTokens,
} from "@/src/lib/api-client";
import type {
  LoginRequest,
  RegisterRequest,
  UserResponse,
} from "@/src/types/api";

interface AuthState {
  user: UserResponse | null;
  accessToken: string | null;
  isLoading: boolean;
  error: string | null;
  _hasHydrated: boolean;
  setHasHydrated: (v: boolean) => void;
  login: (payload: LoginRequest) => Promise<void>;
  register: (payload: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  fetchMe: () => Promise<void>;
  clearError: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      isLoading: false,
      error: null,
      _hasHydrated: false,
      setHasHydrated: (v) => set({ _hasHydrated: v }),

      login: async (payload) => {
        set({ isLoading: true, error: null });
        try {
          const tokens = await api.auth.login(payload);
          if (typeof window !== "undefined")
            localStorage.setItem("access_token", tokens.access_token);
          const user = await api.auth.me();
          set({ user, accessToken: tokens.access_token, isLoading: false });
        } catch (err: any) {
          set({ isLoading: false, error: err.message ?? "Login failed" });
          throw err;
        }
      },

      register: async (payload) => {
        set({ isLoading: true, error: null });
        try {
          await api.auth.register(payload);
          await get().login({
            email: payload.email,
            password: payload.password,
          });
        } catch (err: any) {
          set({
            isLoading: false,
            error: err.message ?? "Registration failed",
          });
          throw err;
        }
      },

      logout: async () => {
        set({ isLoading: true });
        try {
          await api.auth.logout();
        } catch {
        } finally {
          if (typeof window !== "undefined")
            localStorage.removeItem("access_token");
          clearTokens();
          try {
            const { useCartStore } = await import("@/src/store/cart-store");
            useCartStore.getState().clearCartState();
          } catch {}
          set({ user: null, accessToken: null, isLoading: false, error: null });
        }
      },

      fetchMe: async () => {
        const { accessToken } = get();
        if (!accessToken) return;
        hydrateTokens(accessToken);
        if (typeof window !== "undefined")
          localStorage.setItem("access_token", accessToken);
        try {
          const user = await api.auth.me();
          set({ user });
        } catch {
          set({ user: null, accessToken: null });
        }
      },

      clearError: () => set({ error: null }),
    }),
    {
      name: "auth-store",
      storage: createJSONStorage(() =>
        typeof window !== "undefined" ? localStorage : ({} as Storage),
      ),
      partialize: (s) => ({ user: s.user, accessToken: s.accessToken }),
      onRehydrateStorage: () => (state) => {
        // Called once Zustand has finished loading from localStorage
        state?.setHasHydrated(true);
        if (state?.accessToken) {
          hydrateTokens(state.accessToken);
          if (typeof window !== "undefined")
            localStorage.setItem("access_token", state.accessToken);
        }
      },
    },
  ),
);

export const useUser = () => useAuthStore((s) => s.user);
export const useIsAuthenticated = () => useAuthStore((s) => s.user !== null);
export const useHasHydrated = () => useAuthStore((s) => s._hasHydrated);
export const useIsAdmin = () =>
  useAuthStore(
    (s) => s.user?.role === "admin" || s.user?.role === "super_admin",
  );
export const useIsVendor = () => useAuthStore((s) => s.user?.role === "vendor");
