/**
 * Backward-compatible facade. New code may import from `@/src/lib/api`.
 */
export {
  api,
  ApiError,
  clearAuthTokens as clearTokens,
  hydrateAuthTokens as hydrateTokens,
  resolveMediaUrl,
  setAuthTokens as setTokens,
} from "./api";
