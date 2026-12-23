/** Shared HTTP client for both browser and Next.js server components. */

const SERVER_API_URL = process.env.API_URL ?? "http://localhost:8000/api/v1";
const BROWSER_API_URL = process.env.NEXT_PUBLIC_API_URL ?? "/api";

const LEGACY_TOKEN_KEYS = ["access_token", "refresh_token"] as const;
const NO_REFRESH_PATHS = [
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/logout",
] as const;

let accessToken: string | null = null;
let refreshPromise: Promise<string> | null = null;
let refreshAbortController: AbortController | null = null;
let authEpoch = 0;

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

function cancelPendingRefresh(): void {
  refreshAbortController?.abort();
  refreshAbortController = null;
}

export function setAccessToken(token: string | null): void {
  authEpoch += 1;
  accessToken = token;
  refreshPromise = null;
  cancelPendingRefresh();
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function clearLegacyAuthStorage(): void {
  if (typeof window === "undefined") return;
  try {
    for (const key of LEGACY_TOKEN_KEYS) {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Storage may be unavailable in hardened/private browsing contexts.
  }
}

export function clearAuthTokens(): void {
  authEpoch += 1;
  accessToken = null;
  refreshPromise = null;
  cancelPendingRefresh();
  clearLegacyAuthStorage();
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

function shouldAttemptRefresh(path: string): boolean {
  const pathname = path.split("?", 1)[0];
  return !NO_REFRESH_PATHS.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

// lib.dom types LockManager's callback as returning T instead of Promise<T>;
// the Web Locks runtime resolves the callback's promise value directly.
type RefreshLockManager = {
  request<T>(name: string, callback: () => Promise<T>): Promise<T>;
};

function withRefreshLock<T>(task: () => Promise<T>): Promise<T> {
  if (typeof navigator === "undefined") return task();
  const locks = navigator.locks as unknown as RefreshLockManager | undefined;
  if (typeof locks?.request !== "function") return task();
  // Serialize refreshes across tabs so concurrent rotations do not reuse a
  // token that another tab has just replaced.
  return locks.request("phsarkhmer-auth-refresh", () => task());
}

function authStateChangedError(): ApiError {
  return new ApiError(
    409,
    "AUTH_STATE_CHANGED",
    "Authentication state changed while refreshing",
  );
}

async function performRefresh(
  expectedEpoch: number,
  signal: AbortSignal,
): Promise<string> {
  if (expectedEpoch !== authEpoch || signal.aborted) {
    throw authStateChangedError();
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { Accept: "application/json" },
      signal,
    });
  } catch (error) {
    if (expectedEpoch !== authEpoch || signal.aborted) {
      throw authStateChangedError();
    }
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      `Cannot reach the API at ${getApiBaseUrl()}`,
      error,
    );
  }

  const body = await parseResponseBody(response);
  if (expectedEpoch !== authEpoch || signal.aborted) {
    throw authStateChangedError();
  }
  if (!response.ok) {
    if (response.status === 401) {
      accessToken = null;
    }
    throw normalizeError(body, response.status);
  }

  const tokens = body as { access_token?: string } | null;
  if (!tokens?.access_token) {
    throw new ApiError(
      500,
      "INVALID_RESPONSE",
      "Refresh response did not include an access token",
    );
  }
  accessToken = tokens.access_token;
  return tokens.access_token;
}

export function refreshAccessToken(): Promise<string> {
  if (!refreshPromise) {
    const epoch = authEpoch;
    const controller = new AbortController();
    refreshAbortController = controller;
    const promise = withRefreshLock(() =>
      performRefresh(epoch, controller.signal),
    );
    refreshPromise = promise;
    const settle = () => {
      if (refreshPromise === promise) {
        refreshPromise = null;
        if (refreshAbortController === controller) {
          refreshAbortController = null;
        }
      }
    };
    void promise.then(settle, settle);
  }
  return refreshPromise;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true,
): Promise<T> {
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
      credentials: "include",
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
    shouldAttemptRefresh(path) &&
    typeof window !== "undefined"
  ) {
    try {
      await refreshAccessToken();
      return apiFetch<T>(path, options, false);
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "AUTH_STATE_CHANGED")) {
        clearAuthTokens();
      }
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
  retryOnUnauthorized = true,
): Promise<Blob> {
  const headers = new Headers(options.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...options,
      headers,
      credentials: "include",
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
    shouldAttemptRefresh(path) &&
    typeof window !== "undefined"
  ) {
    try {
      await refreshAccessToken();
      return apiFetchBlob(path, options, false);
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "AUTH_STATE_CHANGED")) {
        clearAuthTokens();
      }
      throw error;
    }
  }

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

if (typeof window !== "undefined") {
  // Remove tokens written by pre-cookie releases; credentials now live in
  // memory (access token) and an HttpOnly cookie (refresh token).
  clearLegacyAuthStorage();
}
