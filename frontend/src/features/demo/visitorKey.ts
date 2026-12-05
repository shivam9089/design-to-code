import { create } from 'zustand'

/**
 * A visitor's own API key (BYOK, PLAN.md §7.5). It lives in memory; with "remember for this tab"
 * it also goes to sessionStorage (cleared when the tab closes). Never localStorage, never a URL.
 * It is sent only as the X-Provider-Key header on run requests to this app's own API.
 */
export type VisitorKey = { provider: string; model: string; key: string }

const STORAGE_KEY = 'd2c.visitor-key'

function fromSession(): VisitorKey | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    const parsed = raw ? (JSON.parse(raw) as Partial<VisitorKey>) : null
    return parsed?.key && parsed.provider && parsed.model ? (parsed as VisitorKey) : null
  } catch {
    return null
  }
}

type Store = {
  visitor: VisitorKey | null
  set: (visitor: VisitorKey, remember: boolean) => void
  clear: () => void
}

export const useVisitorKey = create<Store>((set) => ({
  visitor: fromSession(),
  set: (visitor, remember) => {
    if (remember) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(visitor))
    else sessionStorage.removeItem(STORAGE_KEY)
    set({ visitor })
  },
  clear: () => {
    sessionStorage.removeItem(STORAGE_KEY)
    set({ visitor: null })
  },
}))

export const KEY_HEADER = 'X-Provider-Key'

/** Headers for a run request: the visitor's key when one is set. */
export function keyHeaders(): Record<string, string> {
  const visitor = useVisitorKey.getState().visitor
  return visitor ? { [KEY_HEADER]: visitor.key } : {}
}

/** "sk-ant-…a1b2": enough to recognise the key, never the whole thing. */
export const maskKey = (key: string) => (key.length > 12 ? `${key.slice(0, 7)}…${key.slice(-4)}` : '••••')
