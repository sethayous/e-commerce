/**
 * Backward-compatible facade. New code may import from `@/src/lib/api`.
 */
export {
  api,
  ApiError,
  clearAuthTokens as clearTokens,
  clearLegacyAuthStorage,
  getAccessToken as getToken,
  refreshAccessToken,
  resolveMediaUrl,
  setAccessToken as setToken,
} from "./api";
