// Thin fetch wrapper shared by every admin API call. Centralizing this
// means the base URL, auth header, and error handling only need to be
// correct in one place instead of being copy-pasted into every call site.

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1'

/** Thrown for any non-2xx response so callers (and React Query's onError) can catch it. */
export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/**
 * Builds the headers every authenticated request needs.
 * Reads the JWT directly from localStorage, same as the original page did.
 * NOTE: if `auth-store` ever starts exposing the access token itself, swap
 * this for `useAuthStore.getState().accessToken` so there's a single
 * source of truth for the token instead of two.
 */
function getAuthHeaders(): HeadersInit {
  const token = typeof window !== 'undefined' ? localStorage.getItem('access_token') : null
  return {
    Authorization: `Bearer ${token ?? ''}`,
    'Content-Type': 'application/json',
  }
}

/**
 * Authenticated fetch against the API, typed by the caller.
 * Throws ApiError on any non-2xx response, extracting the server's
 * error message when it's available (matches the `{ error: { message } }`
 * shape the backend returns).
 */
export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { ...getAuthHeaders(), ...options.headers },
  })

  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new ApiError(body?.error?.message ?? 'Request failed', res.status)
  }

  // Some endpoints (e.g. DELETE) respond 200/204 with no body at all —
  // res.json() would throw a parse error on that, so only parse when
  // there's actually something to parse.
  const text = await res.text()
  return text ? JSON.parse(text) : (undefined as T)
}

/**
 * Same as apiFetch, but resolves the response as a Blob instead of JSON.
 * Used for file-download endpoints (e.g. CSV/PDF report exports).
 */
export async function apiFetchBlob(path: string, options: RequestInit = {}): Promise<Blob> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { ...getAuthHeaders(), ...options.headers },
  })

  if (!res.ok) {
    throw new ApiError('Request failed', res.status)
  }

  return res.blob()
}
