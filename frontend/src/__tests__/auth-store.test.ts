/**
 * Tests for the Zustand auth store.
 * ─────────────────────────────────────────────────────────────────
 * These tests exercise the store's state transitions directly —
 * no DOM rendering needed.  API calls are mocked via vi.fn() so
 * the tests run without a backend.
 *
 * Run with:
 *   npm test -- auth-store
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { useAuthStore } from "@/src/store/auth-store";

// ── Mock the api-client module so no real HTTP requests fire ───────────────
vi.mock("@/lib/api-client", () => ({
  api: {
    auth: {
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      me: vi.fn(),
    },
  },
  setTokens: vi.fn(),
  clearTokens: vi.fn(),
  hydrateTokens: vi.fn(),
}));

// ── Mock cart-store so logout doesn't fail on missing clearCartState ────────
vi.mock("@/store/cart-store", () => ({
  useCartStore: {
    getState: () => ({ clearCartState: vi.fn() }),
  },
}));

import { api } from "@/src/lib/api-client";

const mockUser = {
  id: "abc-123",
  email: "test@example.com",
  full_name: "Test User",
  role: "customer",
  is_active: true,
  is_email_verified: true,
  created_at: new Date().toISOString(),
};

// ── Reset store state before every test ──────────────────────────────────────
beforeEach(() => {
  // Reset Zustand state to default
  useAuthStore.setState({
    user: null,
    accessToken: null,
    isLoading: false,
    error: null,
    _hasHydrated: true, // pretend hydration is done so auth checks work
  });
  vi.clearAllMocks();
});

describe("AuthStore", () => {
  describe("initial state", () => {
    it("starts with no user and no token", () => {
      // Reset to truly empty state
      useAuthStore.setState({ user: null, accessToken: null });
      const state = useAuthStore.getState();
      expect(state.user).toBeNull();
      expect(state.accessToken).toBeNull();
      expect(state.isLoading).toBe(false);
    });

    it("isAuthenticated selector returns false when no user", () => {
      useAuthStore.setState({ user: null });
      // The selector is defined as s.user !== null
      const isAuthenticated = useAuthStore.getState().user !== null;
      expect(isAuthenticated).toBe(false);
    });
  });

  describe("login()", () => {
    it("sets user and accessToken on success", async () => {
      // Arrange: mock api.auth.login to return tokens, api.auth.me to return user
      vi.mocked(api.auth.login).mockResolvedValueOnce({
        access_token: "tok_abc",
        refresh_token: "ref_xyz",
        token_type: "bearer",
      });
      vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);

      // Act
      await useAuthStore
        .getState()
        .login({ email: "test@example.com", password: "Pass1234" });

      // Assert
      const state = useAuthStore.getState();
      expect(state.user).toEqual(mockUser);
      expect(state.accessToken).toBe("tok_abc");
      expect(state.isLoading).toBe(false);
      expect(state.error).toBeNull();
    });

    it("sets error and re-throws on failed login", async () => {
      vi.mocked(api.auth.login).mockRejectedValueOnce(
        new Error("Invalid credentials"),
      );

      await expect(
        useAuthStore
          .getState()
          .login({ email: "bad@test.com", password: "wrong" }),
      ).rejects.toThrow("Invalid credentials");

      const state = useAuthStore.getState();
      expect(state.user).toBeNull();
      expect(state.error).toBe("Invalid credentials");
      expect(state.isLoading).toBe(false);
    });

    it("sets isLoading=true during the request", async () => {
      // We want to assert isLoading becomes true DURING the async call.
      // We capture the loading state from inside the mock.
      let loadingDuringCall = false;
      vi.mocked(api.auth.login).mockImplementationOnce(async () => {
        loadingDuringCall = useAuthStore.getState().isLoading;
        return {
          access_token: "tok",
          refresh_token: "ref",
          token_type: "bearer",
        };
      });
      vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);

      await useAuthStore
        .getState()
        .login({ email: "test@example.com", password: "Pass1234" });

      expect(loadingDuringCall).toBe(true);
      // After completion, isLoading should be false again
      expect(useAuthStore.getState().isLoading).toBe(false);
    });
  });

  describe("logout()", () => {
    it("clears user, token, and error on logout", async () => {
      // Arrange: start with a logged-in user
      useAuthStore.setState({
        user: mockUser as any,
        accessToken: "tok_abc",
        error: null,
      });
      vi.mocked(api.auth.logout).mockResolvedValueOnce(undefined);

      // Act
      await useAuthStore.getState().logout();

      // Assert
      const state = useAuthStore.getState();
      expect(state.user).toBeNull();
      expect(state.accessToken).toBeNull();
    });

    it("still clears state even if API call throws", async () => {
      // Network error during logout should not leave the user "logged in"
      useAuthStore.setState({ user: mockUser as any, accessToken: "tok" });
      vi.mocked(api.auth.logout).mockRejectedValueOnce(
        new Error("Network error"),
      );

      await useAuthStore.getState().logout();

      expect(useAuthStore.getState().user).toBeNull();
    });
  });

  describe("register()", () => {
    it("registers and then auto-logs in", async () => {
      vi.mocked(api.auth.register).mockResolvedValueOnce(mockUser);
      vi.mocked(api.auth.login).mockResolvedValueOnce({
        access_token: "tok_new",
        refresh_token: "ref_new",
        token_type: "bearer",
      });
      vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);

      await useAuthStore.getState().register({
        email: "new@test.com",
        password: "Pass1234",
        username: "newuser",
        full_name: "New User",
      });

      expect(useAuthStore.getState().user).toEqual(mockUser);
    });
  });

  describe("clearError()", () => {
    it("clears the error field", () => {
      useAuthStore.setState({ error: "Some error" });
      useAuthStore.getState().clearError();
      expect(useAuthStore.getState().error).toBeNull();
    });
  });

  describe("_hasHydrated flag", () => {
    it("setHasHydrated sets the flag", () => {
      useAuthStore.setState({ _hasHydrated: false });
      useAuthStore.getState().setHasHydrated(true);
      expect(useAuthStore.getState()._hasHydrated).toBe(true);
    });
  });
});
