/**
 * Typed API client.
 *
 * KEY BEHAVIOUR:
 *  - Server components (Next.js SSR, running inside Docker):
 *      Uses API_URL (http://api:8000/api/v1) — the Docker internal hostname.
 *  - Client components (browser):
 *      Uses NEXT_PUBLIC_API_URL (http://localhost:8000/api/v1) — accessible from user's browser.
 *
 * Without this split, server components call http://localhost:8000 which resolves to
 * the frontend container itself (nothing listening there), causing "could not load products".
 */

import type {
  CartResponse,
  CheckoutRequest,
  LoginRequest,
  OrderResponse,
  PaginatedResponse,
  ProductDetail,
  ProductListItem,
  RecommendationResponse,
  RegisterRequest,
  TokenResponse,
  UserResponse,
} from "@/src/types/api";

// ── URL selection: server-side vs browser ────────────────────────────────────
const isServer = typeof window === "undefined";
const BASE_URL = isServer
  ? (process.env.API_URL ?? "http://api:8000/api/v1") // Docker internal
  : (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1"); // Browser
// const BASE_URL =
//   process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
// ── Token store ───────────────────────────────────────────────────────────────
let _accessToken: string | null = null;
let _refreshToken: string | null = null;
let _refreshingPromise: Promise<string> | null = null;

export function setTokens(access: string, refresh: string) {
  _accessToken = access;
  _refreshToken = refresh;

  if (typeof window !== "undefined") {
    localStorage.setItem("access_token", access);
    localStorage.setItem("refresh_token", refresh);
  }
}

export function clearTokens() {
  _accessToken = null;
  _refreshToken = null;

  if (typeof window !== "undefined") {
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
  }
}

export function hydrateTokens(access?: string) {
  if (typeof window !== "undefined") {
    _accessToken = access ?? localStorage.getItem("access_token");
    _refreshToken = localStorage.getItem("refresh_token");
  } else {
    _accessToken = access ?? null;
  }
}

// ── Core fetch ────────────────────────────────────────────────────────────────
export class ApiError extends Error {
  constructor(
    public statusCode: number,
    public code: string,
    message: string,
    public details?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retry = true,
): Promise<T> {
  const url = `${BASE_URL}${path}`;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  console.log("BASE_URL =", BASE_URL);
  console.log("REQUEST =", url);
  if (_accessToken) headers["Authorization"] = `Bearer ${_accessToken}`;

  let res: Response;
  try {
    res = await fetch(url, { ...options, headers });
  } catch (err) {
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      `Cannot reach API at ${url}. Is the backend running?`,
    );
  }

  if (res.status === 401 && retry && _refreshToken) {
    if (!_refreshingPromise) {
      _refreshingPromise = refreshAccessToken().finally(() => {
        _refreshingPromise = null;
      });
    }
    try {
      _accessToken = await _refreshingPromise;
      return apiFetch<T>(path, options, false);
    } catch {
      clearTokens();
      throw new ApiError(
        401,
        "UNAUTHORIZED",
        "Session expired. Please log in again.",
      );
    }
  }

  if (!res.ok) {
    let body: any = {};
    try {
      body = await res.json();
    } catch {}
    const err = body.error;
    throw new ApiError(
      res.status,
      err?.code ?? "HTTP_ERROR",
      err?.message ?? `HTTP ${res.status}`,
      err?.details,
    );
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

async function refreshAccessToken(): Promise<string> {
  if (!_refreshToken) throw new Error("No refresh token");
  const res = await fetch(`${BASE_URL}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: _refreshToken }),
  });
  if (!res.ok) throw new Error("Refresh failed");
  const data: TokenResponse = await res.json();
  setTokens(data.access_token, data.refresh_token);
  return data.access_token;
}

// ── Helpers ───────────────────────────────────────────────────────────────────
const get = <T>(path: string) => apiFetch<T>(path, { method: "GET" });
const post = <T>(path: string, body?: unknown) =>
  apiFetch<T>(path, {
    method: "POST",
    body: body != null ? JSON.stringify(body) : undefined,
  });
const del = <T>(path: string) => apiFetch<T>(path, { method: "DELETE" });

function qs(params: Record<string, unknown>): string {
  const p = Object.entries(params)
    .filter(([, v]) => v != null && v !== "")
    .map(
      ([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`,
    )
    .join("&");
  return p ? `?${p}` : "";
}

// ── API namespaces ────────────────────────────────────────────────────────────
export const api = {
  auth: {
    register: (payload: RegisterRequest) =>
      post<UserResponse>("/auth/register", payload),
    login: async (payload: LoginRequest): Promise<TokenResponse> => {
      const tokens = await post<TokenResponse>("/auth/login", payload);
      setTokens(tokens.access_token, tokens.refresh_token);
      return tokens;
    },
    logout: async () => {
      const rt = _refreshToken;
      clearTokens();
      if (rt) await post("/auth/logout", { refresh_token: rt }).catch(() => {});
    },
    me: () => get<UserResponse>("/auth/me"),
  },

  products: {
    list: (
      params: {
        q?: string;
        category_id?: string;
        min_price?: number;
        max_price?: number;
        is_featured?: boolean;
        page?: number;
        page_size?: number;
        sort_by?: string;
        sort_dir?: "asc" | "desc";
      } = {},
    ) => get<PaginatedResponse<ProductListItem>>(`/products${qs(params)}`),
    get: (slug: string) => get<ProductDetail>(`/products/${slug}`),
    similar: (id: string, limit = 8) =>
      get<RecommendationResponse>(`/products/${id}/similar?limit=${limit}`),
    trackView: (id: string) => post(`/products/${id}/views`).catch(() => {}),
  },

  categories: {
    list: () =>
      get<
        { id: string; name: string; slug: string; parent_id: string | null }[]
      >("/categories"),
  },

  cart: {
    get: () => get<CartResponse>("/cart"),
    addItem: (productId: string, quantity = 1, variantId?: string) =>
      post("/cart/items", {
        product_id: productId,
        quantity,
        variant_id: variantId,
      }),
    removeItem: (itemId: string) => del(`/cart/items/${itemId}`),
    clear: () => del("/cart"),
  },

  orders: {
    list: (page = 1) =>
      get<{ items: OrderResponse[]; page: number }>(`/orders?page=${page}`),
    get: (id: string) => get<OrderResponse>(`/orders/${id}`),
    checkout: (payload: CheckoutRequest) =>
      post<OrderResponse>("/orders/checkout", payload),
    cancel: (id: string) => post<OrderResponse>(`/orders/${id}/cancel`),
  },

  recommendations: {
    get: (limit = 10) =>
      get<RecommendationResponse>(`/recommendations?limit=${limit}`),
  },

  analytics: {
    track: (eventType: string, productId?: string) =>
      post(
        `/analytics/events${qs({ event_type: eventType, product_id: productId })}`,
      ).catch(() => {}),
  },

  chatbot: {
    sendMessage: (message: string, sessionId?: string) =>
      post<{ session_id: string; reply: string }>(
        `/chatbot/message${qs({ message, session_id: sessionId })}`,
      ),
    getHistory: (sessionId: string) =>
      get<{
        session_id: string;
        messages: Array<{ role: string; content: string; ts: string }>;
      }>(`/chatbot/history?session_id=${sessionId}`),
    rate: (sessionId: string, rating: number) =>
      post(`/chatbot/rate${qs({ session_id: sessionId, rating })}`),
  },
};
