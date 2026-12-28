import { afterEach, describe, expect, it, vi } from "vitest";
import { newCheckoutIdempotencyKey } from "@/src/lib/checkout-idempotency";

const BACKEND_KEY_PATTERN = /^[A-Za-z0-9._:-]+$/;

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("newCheckoutIdempotencyKey", () => {
  it("creates unique keys accepted by the checkout API", () => {
    const first = newCheckoutIdempotencyKey();
    const second = newCheckoutIdempotencyKey();

    expect(first).not.toBe(second);
    expect(first.startsWith("checkout-")).toBe(true);
    expect(first).toMatch(BACKEND_KEY_PATTERN);
    expect(first.length).toBeLessThanOrEqual(128);
  });

  it("falls back when crypto.randomUUID is unavailable", () => {
    vi.stubGlobal("crypto", {});
    vi.spyOn(Math, "random").mockReturnValue(0.5);

    const key = newCheckoutIdempotencyKey();

    expect(key).toMatch(/^checkout-[a-z0-9]+-i$/);
    expect(key).toMatch(BACKEND_KEY_PATTERN);
    expect(key.length).toBeLessThanOrEqual(128);
  });
});
