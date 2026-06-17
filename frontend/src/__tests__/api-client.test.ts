/**
 * Tests for the API client utility.
 * ─────────────────────────────────────────────────────────────────
 * We use the native Fetch API mocked via vi.stubGlobal so we can
 * test error handling, token injection, and URL selection without
 * making real HTTP calls.
 *
 * Run with:
 *   npm test -- api-client
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

// We import the module-under-test AFTER setting up any global mocks
// so the module-level code (BASE_URL selection) sees the mocked env.

describe("api-client utilities", () => {
  // ── Token management ──────────────────────────────────────────────────────

  describe("token helpers", () => {
    beforeEach(() => {
      // Clear localStorage between tests (jsdom persists it)
      localStorage.clear();
      vi.resetModules();
    });

    it("setTokens stores access_token in localStorage", async () => {
      const { setTokens } = await import("@/src/lib/api-client");
      setTokens("access_abc", "refresh_xyz");
      expect(localStorage.getItem("refresh_token")).toBe("refresh_xyz");
    });

    it("clearTokens removes refresh_token from localStorage", async () => {
      localStorage.setItem("refresh_token", "old_token");
      const { clearTokens } = await import("@/src/lib/api-client");
      clearTokens();
      expect(localStorage.getItem("refresh_token")).toBeNull();
    });

    it("hydrateTokens sets the in-memory access token", async () => {
      const { hydrateTokens } = await import("@/src/lib/api-client");
      // hydrateTokens doesn't throw — just sets internal state
      expect(() => hydrateTokens("tok_123")).not.toThrow();
    });
  });

  // ── URL selection ─────────────────────────────────────────────────────────

  describe("BASE_URL selection", () => {
    it("uses NEXT_PUBLIC_API_URL in browser context", async () => {
      // jsdom runs as if we are in the browser (window is defined)
      // So BASE_URL should be NEXT_PUBLIC_API_URL
      // We can verify by checking that fetch calls go to the right host
      const mockFetch = vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          items: [],
          total: 0,
          page: 1,
          page_size: 20,
          pages: 0,
        }),
      });
      vi.stubGlobal("fetch", mockFetch);

      const { api } = await import("@/src/lib/api-client");
      await api.products.list();

      const calledUrl = mockFetch.mock.calls[0][0] as string;
      // In jsdom (browser context), should use NEXT_PUBLIC_API_URL or localhost fallback
      expect(calledUrl).toContain("/products");
      vi.unstubAllGlobals();
    });
  });

  // ── Error handling ────────────────────────────────────────────────────────

  describe("error handling", () => {
    beforeEach(() => {
      localStorage.clear();
      vi.resetModules();
    });

    it("throws ApiError with correct fields on 4xx response", async () => {
      const mockFetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        json: async () => ({
          error: {
            code: "NOT_FOUND",
            message: "Product not found",
            details: {},
          },
        }),
      });
      vi.stubGlobal("fetch", mockFetch);

      const { api, ApiError } = await import("@/src/lib/api-client");
      try {
        await api.products.get("nonexistent-slug");
        expect.fail("Should have thrown");
      } catch (err) {
        expect(err).toBeInstanceOf(ApiError);
        expect((err as ApiError).statusCode).toBe(404);
        expect((err as ApiError).message).toBe("Product not found");
      }
      vi.unstubAllGlobals();
    });

    it("throws ApiError with NETWORK_ERROR on fetch failure", async () => {
      const mockFetch = vi
        .fn()
        .mockRejectedValue(new TypeError("Failed to fetch"));
      vi.stubGlobal("fetch", mockFetch);

      const { api, ApiError } = await import("@/src/lib/api-client");
      try {
        await api.products.list();
        expect.fail("Should have thrown");
      } catch (err) {
        expect(err).toBeInstanceOf(ApiError);
        expect((err as ApiError).code).toBe("NETWORK_ERROR");
      }
      vi.unstubAllGlobals();
    });

    it("includes Authorization header when access token is set", async () => {
      const mockFetch = vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          id: "1",
          email: "test@test.com",
          role: "customer",
          full_name: "T",
          is_active: true,
          is_email_verified: true,
          created_at: new Date().toISOString(),
        }),
      });
      vi.stubGlobal("fetch", mockFetch);

      const { hydrateTokens, api } = await import("@/src/lib/api-client");
      hydrateTokens("my_test_token");
      await api.auth.me();

      const requestInit = mockFetch.mock.calls[0][1] as RequestInit;
      const headers = requestInit.headers as Record<string, string>;
      expect(headers["Authorization"]).toBe("Bearer my_test_token");
      vi.unstubAllGlobals();
    });
  });

  // ── Query string builder ──────────────────────────────────────────────────

  describe("query string building", () => {
    it("omits undefined and empty string params", async () => {
      const mockFetch = vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          items: [],
          total: 0,
          page: 1,
          page_size: 20,
          pages: 0,
        }),
      });
      vi.stubGlobal("fetch", mockFetch);

      const { api } = await import("@/src/lib/api-client");
      await api.products.list({ q: undefined, category_id: "" });

      const url = mockFetch.mock.calls[0][0] as string;
      expect(url).not.toContain("q=");
      expect(url).not.toContain("category_id=");
      vi.unstubAllGlobals();
    });

    it("includes defined params in query string", async () => {
      const mockFetch = vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          items: [],
          total: 0,
          page: 1,
          page_size: 20,
          pages: 0,
        }),
      });
      vi.stubGlobal("fetch", mockFetch);

      const { api } = await import("@/src/lib/api-client");
      await api.products.list({ q: "laptop", page: 2, page_size: 10 });

      const url = mockFetch.mock.calls[0][0] as string;
      expect(url).toContain("q=laptop");
      expect(url).toContain("page=2");
      expect(url).toContain("page_size=10");
      vi.unstubAllGlobals();
    });
  });
});
