/**
 * Vitest Configuration
 * ====================
 * Sets up the test environment for all frontend tests.
 *
 * Key choices:
 *   - environment: "jsdom"  — simulates a browser DOM so React components
 *     can render without a real browser (happy-dom is faster but jsdom is
 *     more compatible with @testing-library/react)
 *   - setupFiles: run global test setup (jest-dom matchers, fetch mock) before
 *     every test file
 *   - globals: true  — lets you write `describe/it/expect` without importing
 *     them (matches Jest's API so tests read naturally)
 *   - alias  — mirrors the tsconfig "@/" path alias so imports like
 *     "@/store/auth-store" resolve correctly in tests
 */

import { defineConfig } from "vitest/config";
import path from "path";

export default defineConfig({
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/__tests__/setup.ts"],
    css: false, // skip CSS processing — not needed for logic tests
    coverage: {
      provider: "v8",
      reporter: ["text", "html"],
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/__tests__/**"],
    },
  },
  resolve: {
    alias: {
      // Mirror the TypeScript path alias so "@/..." imports resolve in tests
      "@": path.resolve(__dirname, "./src"),
    },
  },
});
