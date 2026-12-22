import React from "react";
import "@testing-library/jest-dom";
import { vi } from "vitest";

// Node 26+ defines an experimental `globalThis.localStorage` getter that
// returns undefined unless started with --localstorage-file. Vitest's jsdom
// environment skips copying window storage because the global already exists,
// so bind jsdom's real Storage objects explicitly (affects Node 24+ too).
const jsdomWindow = (
  globalThis as {
    jsdom?: { window?: { localStorage?: Storage; sessionStorage?: Storage } };
  }
).jsdom?.window;
if (jsdomWindow) {
  for (const key of ["localStorage", "sessionStorage"] as const) {
    const storage = jsdomWindow[key];
    if (storage) {
      Object.defineProperty(globalThis, key, {
        value: storage,
        configurable: true,
        writable: true,
      });
    }
  }
}

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => ({ get: vi.fn(() => null) }),
  useParams: () => ({}),
  usePathname: () => "/",
}));

vi.mock("next/image", () => ({
  default: (props: React.ImgHTMLAttributes<HTMLImageElement>) =>
    React.createElement("img", props),
}));

vi.mock("react-hot-toast", () => ({
  default: { success: vi.fn(), error: vi.fn(), loading: vi.fn() },
  toast: { success: vi.fn(), error: vi.fn(), loading: vi.fn() },
  Toaster: () => null,
}));
