import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'
import '@testing-library/jest-dom/vitest'

// jsdom has no ResizeObserver; a no-op is enough (components render at scale 1 in tests).
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver

// Without vitest globals, Testing Library can't register its own cleanup: unmount after each test.
afterEach(() => cleanup())
