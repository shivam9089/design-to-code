import { useRef, useState, type PointerEvent } from 'react'
import type { Region } from '../../api/runs.ts'

const MIN_SIZE = 0.01 // ignore clicks without a drag

/** Transparent layer over the preview: drag to select a region, reported in fractions (0–1). */
export function RegionSelector({ region, onChange }: { region: Region | null; onChange: (r: Region | null) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const [start, setStart] = useState<{ x: number; y: number } | null>(null)
  const [draft, setDraft] = useState<Region | null>(null)

  const point = (e: PointerEvent) => {
    const box = ref.current!.getBoundingClientRect()
    return {
      x: Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)),
      y: Math.min(1, Math.max(0, (e.clientY - box.top) / box.height)),
    }
  }
  const rect = (a: { x: number; y: number }, b: { x: number; y: number }): Region => ({
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    width: Math.abs(a.x - b.x),
    height: Math.abs(a.y - b.y),
  })

  const shown = draft ?? region
  return (
    <div
      ref={ref}
      data-testid="region-selector"
      className="absolute inset-0 z-10 cursor-crosshair bg-violet-500/5"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture?.(e.pointerId)
        const p = point(e)
        setStart(p)
        setDraft({ ...p, width: 0, height: 0 })
      }}
      onPointerMove={(e) => start && setDraft(rect(start, point(e)))}
      onPointerUp={(e) => {
        if (!start) return
        const r = rect(start, point(e))
        setStart(null)
        setDraft(null)
        onChange(r.width >= MIN_SIZE && r.height >= MIN_SIZE ? r : null)
      }}
    >
      {shown && (
        <div
          className="pointer-events-none absolute border-2 border-violet-600 bg-violet-500/15"
          style={{
            left: `${shown.x * 100}%`,
            top: `${shown.y * 100}%`,
            width: `${shown.width * 100}%`,
            height: `${shown.height * 100}%`,
          }}
        />
      )}
    </div>
  )
}
