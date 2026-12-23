import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/src/lib/api", () => ({
  api: {
    auth: {
      login: vi.fn(),
      register: vi.fn(),
      logout: vi.fn(),
      me: vi.fn(),
    },
  },
}));

vi.mock("@/src/lib/api/client", () => {
  class MockApiError extends Error {
    constructor(
      public readonly statusCode: number,
      public readonly code: string,
      message: string,
    ) {
      super(message);
      this.name = "ApiError";
    }
  }
  return {
    ApiError: MockApiError,
    clearAuthTokens: vi.fn(),
    getAccessToken: vi.fn(() => null),
    refreshAccessToken: vi.fn(),
  };
});

vi.mock("@/src/store/cart-store", () => ({
  useCartStore: {
    getState: () => ({ clearCartState: vi.fn(), fetchCart: vi.fn() }),
  },
}));

import { api } from "@/src/lib/api";
import {
  ApiError,
  clearAuthTokens,
  getAccessToken,
  refreshAccessToken,
} from "@/src/lib/api/client";
import { useAuthStore } from "@/src/store/auth-store";

const mockUser = {
  id: "abc-123",
  email: "test@example.com",
  username: "testuser",
  full_name: "Test User",
  phone: null,
  role: "customer" as const,
  is_active: true,
  is_email_verified: true,
  avatar_url: null,
  created_at: new Date().toISOString(),
};

const tokenResponse = {
  access_token: "access-token",
  token_type: "bearer",
  expires_in: 1800,
};

beforeEach(() => {
  useAuthStore.setState({
    user: null,
    isLoading: false,
    error: null,
    _hasHydrated: true,
  });
  vi.clearAllMocks();
});

describe("Auth store", () => {
  it("logs in and loads the authenticated user", async () => {
    vi.mocked(api.auth.login).mockResolvedValueOnce(tokenResponse);
    vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);

    await useAuthStore.getState().login({
      email: "test@example.com",
      password: "Password123!",
    });

    expect(useAuthStore.getState().user).toEqual(mockUser);
    expect(useAuthStore.getState().isLoading).toBe(false);
    expect(useAuthStore.getState().error).toBeNull();
  });

  it("surfaces a failed login", async () => {
    vi.mocked(api.auth.login).mockRejectedValueOnce(
      new Error("Invalid credentials"),
    );

    await expect(
      useAuthStore.getState().login({
        email: "bad@example.com",
        password: "wrong",
      }),
    ).rejects.toThrow("Invalid credentials");

    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().error).toBe("Invalid credentials");
  });

  it("registers and signs in", async () => {
    vi.mocked(api.auth.register).mockResolvedValueOnce(mockUser);
    vi.mocked(api.auth.login).mockResolvedValueOnce(tokenResponse);
    vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);

    await useAuthStore.getState().register({
      email: "test@example.com",
      username: "testuser",
      full_name: "Test User",
      password: "Password123!",
    });

    expect(useAuthStore.getState().user).toEqual(mockUser);
  });

  it("always clears the user during logout", async () => {
    useAuthStore.setState({ user: mockUser });
    vi.mocked(api.auth.logout).mockRejectedValueOnce(new Error("offline"));

    await useAuthStore.getState().logout();

    expect(useAuthStore.getState().user).toBeNull();
  });

  it("restores the session from the refresh cookie when no access token exists", async () => {
    vi.mocked(refreshAccessToken).mockResolvedValueOnce("access-token");
    vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);
    useAuthStore.setState({ user: mockUser });

    await useAuthStore.getState().fetchMe();

    expect(refreshAccessToken).toHaveBeenCalledTimes(1);
    expect(api.auth.me).toHaveBeenCalledTimes(1);
    expect(useAuthStore.getState().user).toEqual(mockUser);
  });

  it("skips refresh when an access token is already in memory", async () => {
    vi.mocked(getAccessToken).mockReturnValueOnce("access-token");
    vi.mocked(api.auth.me).mockResolvedValueOnce(mockUser);
    useAuthStore.setState({ user: mockUser });

    await useAuthStore.getState().fetchMe();

    expect(refreshAccessToken).not.toHaveBeenCalled();
    expect(api.auth.me).toHaveBeenCalledTimes(1);
  });

  it("clears the session when refresh is rejected", async () => {
    vi.mocked(refreshAccessToken).mockRejectedValueOnce(
      new ApiError(401, "UNAUTHORIZED", "Invalid or revoked refresh token"),
    );
    useAuthStore.setState({ user: mockUser });

    await useAuthStore.getState().fetchMe();

    expect(clearAuthTokens).toHaveBeenCalled();
    expect(useAuthStore.getState().user).toBeNull();
  });

  it("keeps the cached user on a temporary network failure", async () => {
    vi.mocked(refreshAccessToken).mockRejectedValueOnce(
      new ApiError(0, "NETWORK_ERROR", "Cannot reach the API"),
    );
    useAuthStore.setState({ user: mockUser });

    await useAuthStore.getState().fetchMe();

    expect(clearAuthTokens).not.toHaveBeenCalled();
    expect(useAuthStore.getState().user).toEqual(mockUser);
  });

  it("clears stored errors", () => {
    useAuthStore.setState({ error: "Error" });
    useAuthStore.getState().clearError();
    expect(useAuthStore.getState().error).toBeNull();
  });
});
