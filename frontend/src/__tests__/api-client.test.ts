import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("API client", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.resetModules();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("keeps the access token in memory and clears legacy local storage tokens", async () => {
    localStorage.setItem("access_token", "legacy-access");
    localStorage.setItem("refresh_token", "legacy-refresh");
    const { clearTokens, getToken, setToken } = await import(
      "@/src/lib/api-client"
    );

    expect(localStorage.getItem("access_token")).toBeNull();
    expect(localStorage.getItem("refresh_token")).toBeNull();

    setToken("access-token");
    expect(getToken()).toBe("access-token");
    expect(localStorage.getItem("access_token")).toBeNull();
    expect(localStorage.getItem("refresh_token")).toBeNull();

    clearTokens();
    expect(getToken()).toBeNull();
  });

  it("refreshes from the HttpOnly cookie with credentials included", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        jsonResponse({ access_token: "fresh-token", expires_in: 3600 }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const { getAccessToken, refreshAccessToken } = await import(
      "@/src/lib/api/client"
    );
    const token = await refreshAccessToken();

    expect(token).toBe("fresh-token");
    expect(getAccessToken()).toBe("fresh-token");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/auth/refresh");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(init.body).toBeUndefined();
    expect(localStorage.getItem("refresh_token")).toBeNull();
  });

  it("deduplicates concurrent refresh requests (single-flight)", async () => {
    let resolveRefresh!: (response: Response) => void;
    const refreshResponse = new Promise<Response>((resolve) => {
      resolveRefresh = resolve;
    });
    const fetchMock = vi.fn().mockReturnValue(refreshResponse);
    vi.stubGlobal("fetch", fetchMock);

    const { refreshAccessToken } = await import("@/src/lib/api/client");
    const first = refreshAccessToken();
    const second = refreshAccessToken();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    resolveRefresh(
      jsonResponse({ access_token: "shared-token", expires_in: 3600 }),
    );
    await expect(Promise.all([first, second])).resolves.toEqual([
      "shared-token",
      "shared-token",
    ]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("uses the Web Locks API to serialize refreshes across tabs", async () => {
    const request = vi.fn((_name: string, callback: () => Promise<Response>) =>
      callback(),
    );
    vi.stubGlobal("navigator", { locks: { request } });
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ access_token: "locked-token", expires_in: 3600 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const { refreshAccessToken } = await import("@/src/lib/api/client");
    await expect(refreshAccessToken()).resolves.toBe("locked-token");
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0][0]).toBe("phsarkhmer-auth-refresh");
  });

  it("refreshes once when concurrent API requests receive 401", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/auth/refresh")) {
          return jsonResponse({ access_token: "fresh-token", expires_in: 3600 });
        }
        const headers = new Headers(init?.headers);
        if (headers.get("Authorization") === "Bearer fresh-token") {
          return jsonResponse({ url });
        }
        return jsonResponse(
          { error: { code: "UNAUTHORIZED", message: "Expired" } },
          401,
        );
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    const { apiFetch } = await import("@/src/lib/api/client");
    const [products, categories] = await Promise.all([
      apiFetch<{ url: string }>("/products"),
      apiFetch<{ url: string }>("/categories"),
    ]);

    const refreshCalls = fetchMock.mock.calls.filter(([input]) =>
      String(input).endsWith("/auth/refresh"),
    );
    expect(refreshCalls).toHaveLength(1);
    expect(products.url).toContain("/products");
    expect(categories.url).toContain("/categories");
    expect(fetchMock).toHaveBeenCalledTimes(5);
  });

  it("clears the in-memory token when refresh is rejected", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          { error: { code: "UNAUTHORIZED", message: "Expired" } },
          401,
        ),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: "UNAUTHORIZED",
              message: "Invalid or revoked refresh token",
            },
          },
          401,
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    const { api, getToken, setToken } = await import("@/src/lib/api-client");
    setToken("stale-token");
    await expect(api.auth.me()).rejects.toMatchObject({
      statusCode: 401,
      message: "Invalid or revoked refresh token",
    });
    expect(getToken()).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("does not restore the access token when auth is cleared mid-refresh", async () => {
    let resolveRefresh!: (response: Response) => void;
    const refreshResponse = new Promise<Response>((resolve) => {
      resolveRefresh = resolve;
    });
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(refreshResponse));

    const { clearAuthTokens, getAccessToken, refreshAccessToken } = await import(
      "@/src/lib/api/client"
    );
    const pending = refreshAccessToken();
    clearAuthTokens();
    resolveRefresh(
      jsonResponse({ access_token: "stale-token", expires_in: 3600 }),
    );

    await expect(pending).rejects.toMatchObject({
      statusCode: 409,
      code: "AUTH_STATE_CHANGED",
    });
    expect(getAccessToken()).toBeNull();
  });

  it("aborts the in-flight refresh request when auth is cleared", async () => {
    let signal: AbortSignal | null | undefined;
    let rejectRefresh!: (error: Error) => void;
    const fetchMock = vi.fn(
      (_input: RequestInfo | URL, init?: RequestInit) => {
        signal = init?.signal;
        return new Promise<Response>((_resolve, reject) => {
          rejectRefresh = reject;
        });
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    const { clearAuthTokens, refreshAccessToken } = await import(
      "@/src/lib/api/client"
    );
    const pending = refreshAccessToken();
    expect(signal?.aborted).toBe(false);
    clearAuthTokens();
    expect(signal?.aborted).toBe(true);
    rejectRefresh(Object.assign(new Error("aborted"), { name: "AbortError" }));

    await expect(pending).rejects.toMatchObject({
      statusCode: 409,
      code: "AUTH_STATE_CHANGED",
    });
  });

  it("does not let an in-flight refresh overwrite a newly set token", async () => {
    let resolveRefresh!: (response: Response) => void;
    const refreshResponse = new Promise<Response>((resolve) => {
      resolveRefresh = resolve;
    });
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(refreshResponse));

    const { getAccessToken, refreshAccessToken, setAccessToken } = await import(
      "@/src/lib/api/client"
    );
    const pending = refreshAccessToken();
    setAccessToken("new-login-token");
    resolveRefresh(
      jsonResponse({ access_token: "old-session-token", expires_in: 3600 }),
    );

    await expect(pending).rejects.toMatchObject({
      statusCode: 409,
      code: "AUTH_STATE_CHANGED",
    });
    expect(getAccessToken()).toBe("new-login-token");
  });

  it("retries a 401 request after refreshing the access token", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          { error: { code: "UNAUTHORIZED", message: "Expired" } },
          401,
        ),
      )
      .mockResolvedValueOnce(
        jsonResponse({ access_token: "fresh-token", expires_in: 3600 }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          id: "user-1",
          email: "test@example.com",
          username: "test",
          full_name: "Test User",
          role: "customer",
          is_active: true,
          is_email_verified: true,
          avatar_url: null,
          created_at: new Date().toISOString(),
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const { api } = await import("@/src/lib/api-client");
    const user = await api.auth.me();

    expect(user.email).toBe("test@example.com");
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(String(fetchMock.mock.calls[0][0])).toContain("/auth/me");
    expect(String(fetchMock.mock.calls[1][0])).toContain("/auth/refresh");
    const retryRequest = fetchMock.mock.calls[2][1] as RequestInit;
    const retryHeaders = new Headers(retryRequest.headers);
    expect(retryHeaders.get("Authorization")).toBe("Bearer fresh-token");
  });

  it("does not attempt a refresh when login fails", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        jsonResponse({ detail: "Invalid email or password" }, 401),
      );
    vi.stubGlobal("fetch", fetchMock);

    const { api } = await import("@/src/lib/api-client");
    await expect(
      api.auth.login({ email: "bad@example.com", password: "wrong" }),
    ).rejects.toThrow("Invalid email or password");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain("/auth/login");
  });

  it("logs out via the cookie and clears the in-memory access token", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    const { api, getToken, setToken } = await import(
      "@/src/lib/api-client"
    );
    setToken("access-token");
    await api.auth.logout();

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/auth/logout");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(init.body).toBeUndefined();
    expect(getToken()).toBeNull();
  });

  it("uses the backend slug route for product detail", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        id: crypto.randomUUID(),
        name: "Product",
        slug: "product",
        description: "Description",
        base_price: "10.00",
        average_rating: "0.00",
        review_count: 0,
        view_count: 0,
        is_featured: false,
        is_active: true,
        category_id: crypto.randomUUID(),
        vendor_id: crypto.randomUUID(),
        images: [],
        variants: [],
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const { api } = await import("@/src/lib/api-client");
    await api.products.getBySlug("product");

    expect(String(fetchMock.mock.calls[0][0])).toContain(
      "/products/slug/product",
    );
  });

  it("sends variant_id when adding a cart item", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ id: crypto.randomUUID(), items: [], subtotal: "0.00" }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const { api } = await import("@/src/lib/api-client");
    await api.cart.addItem("variant-id", 2);

    const request = fetchMock.mock.calls[0][1] as RequestInit;
    expect(JSON.parse(String(request.body))).toEqual({
      variant_id: "variant-id",
      quantity: 2,
    });
  });

  it("normalizes FastAPI errors into ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ detail: "Product not found" }, 404),
      ),
    );

    const { ApiError, api } = await import("@/src/lib/api-client");
    await expect(api.products.getBySlug("missing")).rejects.toMatchObject({
      name: ApiError.name,
      statusCode: 404,
      message: "Product not found",
    });
  });

  it("keeps backend media on the same-origin static proxy", async () => {
    const { resolveMediaUrl } = await import("@/src/lib/api-client");

    expect(resolveMediaUrl("/static/products/item.jpg")).toBe(
      "/static/products/item.jpg",
    );
    expect(
      resolveMediaUrl("http://localhost:3000/static/profiles/vendor.jpg"),
    ).toBe("/static/profiles/vendor.jpg");
    expect(resolveMediaUrl("https://cdn.example.com/item.jpg")).toBe(
      "https://cdn.example.com/item.jpg",
    );
    expect(resolveMediaUrl(null)).toBe("/placeholder-product.png");
  });

  it("omits empty query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        items: [],
        total: 0,
        page: 1,
        page_size: 20,
        pages: 0,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const { api } = await import("@/src/lib/api-client");
    await api.products.list({ q: undefined, category_id: "", page: 2 });

    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).not.toContain("q=");
    expect(url).not.toContain("category_id=");
    expect(url).toContain("page=2");
  });
});
