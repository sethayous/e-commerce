/** Shared HTTP client for both browser and Next.js server components. */

const SERVER_API_URL = process.env.API_URL ?? "http://localhost:8000/api/v1";
const BROWSER_API_URL = process.env.NEXT_PUBLIC_API_URL ?? "/api";

const ACCESS_KEY = "access_token";
const REFRESH_KEY = "refresh_token";

let accessToken: string | null = null;
let refreshToken: string | null = null;
let refreshPromise: Promise<string> | null = null;

export function getApiBaseUrl(): string {
  return typeof window === "undefined" ? SERVER_API_URL : BROWSER_API_URL;
}

export function resolveMediaUrl(value: string | null | undefined): string {
  if (!value) return "/placeholder-product.png";

  const normalized = value.trim();
  if (!normalized) return "/placeholder-product.png";
  if (/^(?:data:|blob:)/i.test(normalized)) return normalized;

  // Backend uploads are exposed through Next.js' same-origin /static rewrite.
  // Keeping them relative avoids next/image remote-host restrictions and works
  // consistently on localhost, Docker, LAN addresses, and production domains.
  if (normalized.startsWith("/")) return normalized;
  if (normalized.startsWith("static/")) return `/${normalized}`;

  if (/^https?:/i.test(normalized)) {
    try {
      const url = new URL(normalized);
      if (url.pathname.startsWith("/static/")) {
        return `${url.pathname}${url.search}${url.hash}`;
      }
    } catch {
      return "/placeholder-product.png";
    }
    return normalized;
  }

  return `/${normalized.replace(/^\/+/, "")}`;
}

export function setAuthTokens(access: string, refresh: string): void {
  accessToken = access;
  refreshToken = refresh;
  if (typeof window !== "undefined") {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
  }
}

export function hydrateAuthTokens(): void {
  if (typeof window === "undefined") return;
  accessToken = localStorage.getItem(ACCESS_KEY);
  refreshToken = localStorage.getItem(REFRESH_KEY);
}

export function clearAuthTokens(): void {
  accessToken = null;
  refreshToken = null;
  if (typeof window !== "undefined") {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  }
}

export function hasStoredAccessToken(): boolean {
  if (typeof window === "undefined") return false;
  return Boolean(localStorage.getItem(ACCESS_KEY));
}

export class ApiError extends Error {
  constructor(
    public readonly statusCode: number,
    public readonly code: string,
    message: string,
    public readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function normalizeError(body: unknown, status: number): ApiError {
  const payload = body as {
    error?: { code?: string; message?: string; details?: unknown };
    detail?: string | Array<{ loc?: unknown[]; msg?: string }>;
    message?: string;
  } | null;

  const validationMessage = Array.isArray(payload?.detail)
    ? payload.detail.map((item) => item.msg).filter(Boolean).join("; ")
    : undefined;

  return new ApiError(
    status,
    payload?.error?.code ?? (status === 422 ? "VALIDATION_ERROR" : "HTTP_ERROR"),
    payload?.error?.message ??
      validationMessage ??
      (typeof payload?.detail === "string" ? payload.detail : undefined) ??
      payload?.message ??
      `Request failed with status ${status}`,
    payload?.error?.details ?? payload?.detail,
  );
}

async function parseResponseBody(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) return response.json();
  const text = await response.text();
  return text || undefined;
}

async function refreshAccessToken(): Promise<string> {
  if (!refreshToken && typeof window !== "undefined") {
    refreshToken = localStorage.getItem(REFRESH_KEY);
  }
  if (!refreshToken) throw new ApiError(401, "NO_REFRESH_TOKEN", "No refresh token");

  const response = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });

  const body = await parseResponseBody(response);
  if (!response.ok) throw normalizeError(body, response.status);

  const tokens = body as {
    access_token: string;
    refresh_token: string;
  };
  setAuthTokens(tokens.access_token, tokens.refresh_token);
  return tokens.access_token;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true,
): Promise<T> {
  if (typeof window !== "undefined" && accessToken === null) {
    hydrateAuthTokens();
  }

  const headers = new Headers(options.headers);
  const isFormData = options.body instanceof FormData;
  if (!isFormData && options.body != null && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...options,
      headers,
    });
  } catch (error) {
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      `Cannot reach the API at ${getApiBaseUrl()}`,
      error,
    );
  }

  if (
    response.status === 401 &&
    retryOnUnauthorized &&
    !path.startsWith("/auth/refresh") &&
    refreshToken
  ) {
    refreshPromise ??= refreshAccessToken().finally(() => {
      refreshPromise = null;
    });
    try {
      await refreshPromise;
      return apiFetch<T>(path, options, false);
    } catch (error) {
      clearAuthTokens();
      throw error;
    }
  }

  const body = await parseResponseBody(response);
  if (!response.ok) throw normalizeError(body, response.status);
  return body as T;
}

export async function apiFetchBlob(
  path: string,
  options: RequestInit = {},
): Promise<Blob> {
  if (typeof window !== "undefined" && accessToken === null) {
    hydrateAuthTokens();
  }
  const headers = new Headers(options.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...options,
    headers,
  });
  if (!response.ok) {
    const body = await parseResponseBody(response);
    throw normalizeError(body, response.status);
  }
  return response.blob();
}

export function buildQuery(params: Record<string, unknown>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    query.set(key, String(value));
  }
  const value = query.toString();
  return value ? `?${value}` : "";
}

export function jsonBody(value: unknown): string {
  return JSON.stringify(value);
}
