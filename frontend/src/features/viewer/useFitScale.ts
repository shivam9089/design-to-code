import { useEffect, useState } from 'react'
import type { Viewport } from '../../api/runs.ts'

/** Scales fixed-size content (the viewport) down to fit the available width. */
export function useFitScale(viewport: Viewport | null) {
  // A callback ref (stored in state) re-runs the effect when the element mounts later,
  // e.g. after the "waiting for render" placeholder is replaced by the preview.
  const [el, ref] = useState<HTMLDivElement | null>(null)
  const [scale, setScale] = useState(1)
  useEffect(() => {
    if (!el || !viewport) return
    const observer = new ResizeObserver(([entry]) =>
      setScale(Math.min(1, entry.contentRect.width / viewport.width)),
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [el, viewport])
  return { ref, scale }
}
