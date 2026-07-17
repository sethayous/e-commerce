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

  it("stores and clears authentication tokens", async () => {
    const { clearTokens, setTokens } = await import("@/src/lib/api-client");

    setTokens("access-token", "refresh-token");
    expect(localStorage.getItem("access_token")).toBe("access-token");
    expect(localStorage.getItem("refresh_token")).toBe("refresh-token");

    clearTokens();
    expect(localStorage.getItem("access_token")).toBeNull();
    expect(localStorage.getItem("refresh_token")).toBeNull();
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
