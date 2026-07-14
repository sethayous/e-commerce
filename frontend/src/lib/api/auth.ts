import type {
  LoginRequest,
  RefreshTokenSession,
  RegisterRequest,
  TokenResponse,
  UserResponse,
} from "@/src/types/api";
import {
  apiFetch,
  clearAuthTokens,
  jsonBody,
  setAuthTokens,
} from "./client";

export const authApi = {
  register: (payload: RegisterRequest) =>
    apiFetch<UserResponse>("/auth/register", {
      method: "POST",
      body: jsonBody(payload),
    }),

  login: async (payload: LoginRequest): Promise<TokenResponse> => {
    const tokens = await apiFetch<TokenResponse>("/auth/login", {
      method: "POST",
      body: jsonBody(payload),
    });
    setAuthTokens(tokens.access_token, tokens.refresh_token);
    return tokens;
  },

  me: () => apiFetch<UserResponse>("/auth/me"),

  logout: async (): Promise<void> => {
    const refresh =
      typeof window !== "undefined"
        ? localStorage.getItem("refresh_token")
        : null;
    try {
      if (refresh) {
        await apiFetch<void>("/auth/logout", {
          method: "POST",
          body: jsonBody({ refresh_token: refresh }),
        });
      }
    } finally {
      clearAuthTokens();
    }
  },

  logoutAll: async (): Promise<void> => {
    try {
      await apiFetch<void>("/auth/logout-all", { method: "POST" });
    } finally {
      clearAuthTokens();
    }
  },

  sessions: () => apiFetch<RefreshTokenSession[]>("/auth/sessions"),
  revokeSession: (tokenId: string) =>
    apiFetch<void>(`/auth/sessions/${tokenId}`, { method: "DELETE" }),
};
