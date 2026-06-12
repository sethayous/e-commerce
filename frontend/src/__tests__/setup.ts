/**
 * Global test setup — runs before every test file.
 *
 * 1. Extends Vitest's `expect` with jest-dom matchers so you can write:
 *       expect(element).toBeInTheDocument()
 *       expect(button).toBeDisabled()
 *
 * 2. Mocks next/navigation so components that call useRouter() don't crash
 *    in the test environment.
 *
 * 3. Provides a minimal localStorage mock (jsdom includes one by default,
 *    but we make it explicit here for clarity).
 */

import '@testing-library/jest-dom'
import { vi } from 'vitest'

// ── Mock Next.js router ────────────────────────────────────────────────────
vi.mock('next/navigation', () => ({
  useRouter:       () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => ({ get: vi.fn(() => null) }),
  useParams:       () => ({}),
  usePathname:     () => '/',
}))

// ── Mock next/image ────────────────────────────────────────────────────────
vi.mock('next/image', () => ({
  // Render a plain <img> so image tests don't need Next.js internals
  default: ({ src, alt, ...props }: any) => {
    // eslint-disable-next-line @next/next/no-img-element
    const el = document.createElement('img')
    el.src = src; el.alt = alt
    return el
  },
}))

// ── Mock react-hot-toast ───────────────────────────────────────────────────
vi.mock('react-hot-toast', () => ({
  default: { success: vi.fn(), error: vi.fn(), loading: vi.fn() },
  toast:   { success: vi.fn(), error: vi.fn(), loading: vi.fn() },
  Toaster: () => null,
}))
