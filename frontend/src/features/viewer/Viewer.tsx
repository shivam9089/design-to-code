import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { assetUrl, fetchRenderHtml, type Viewport } from '../../api/runs.ts'
import { useRunStore } from '../run/runStore.ts'
import { DiffView, OverlayView } from './Compare.tsx'
import { useFitScale } from './useFitScale.ts'

type Tab = 'preview' | 'overlay' | 'diff' | 'original' | 'code' | 'analysis'

function Preview({ runId, viewport }: { runId: string; viewport: Viewport }) {
  const render = useRunStore((s) => s.render)
  const { ref, scale } = useFitScale(viewport)
  const { data: html, error } = useQuery({
    queryKey: ['render-html', runId, render?.seq],
    queryFn: () => fetchRenderHtml(runId),
    enabled: Boolean(render?.hasScreenshot),
  })

  if (!render) return <Empty>The preview appears once the code is rendered.</Empty>
  if (render.buildErrors.length > 0) {
    return (
      <ErrorList title="The generated code did not build" items={render.buildErrors.map((e) =>
        `${e.file ?? ''}${e.line ? `:${e.line}` : ''} ${e.message}`)} />
    )
  }
  if (error) return <Empty>{(error as Error).message}</Empty>

  return (
    <div className="space-y-3">
      {render.consoleErrors.length > 0 && (
        <ErrorList title="Runtime errors in the preview" items={render.consoleErrors} />
      )}
      <div ref={ref} className="w-full">
        <div
          className="overflow-hidden rounded-lg border border-slate-200 bg-white"
          style={{ width: viewport.width * scale, height: viewport.height * scale }}
        >
          {html && (
            // No allow-same-origin: generated code can't reach the app's origin, cookies or API.
            <iframe
              title="Generated UI preview"
              sandbox="allow-scripts"
              srcDoc={html}
              width={viewport.width}
              height={viewport.height}
              style={{ transform: `scale(${scale})`, transformOrigin: 'top left', border: 0 }}
            />
          )}
        </div>
      </div>
      <p className="text-xs text-slate-400">
        {viewport.width}×{viewport.height} px{scale < 1 && ` · shown at ${Math.round(scale * 100)}%`}
      </p>
    </div>
  )
}

function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-slate-200 text-sm text-slate-400">
      {children}
    </div>
  )
}

function ErrorList({ title, items }: { title: string; items: string[] }) {
  return (
    <div role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-800">
      <p className="font-medium">{title}</p>
      <ul className="mt-1 list-inside list-disc font-mono text-xs">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  )
}

export function Viewer() {
  const { runId, viewport, files, streamingCode, analysis, status, render, score } = useRunStore()

  // Follow the run automatically (code tab while code streams, preview once rendered),
  // but keep the user's own tab choice until the run reaches its next phase.
  const streaming = streamingCode.length > 0 && !files['App.tsx']
  const phase = `${runId}:${render ? `render-${render.seq}` : streaming ? 'streaming' : 'waiting'}`
  const autoTab: Tab = streaming ? 'code' : 'preview'
  const [choice, setChoice] = useState<{ phase: string; tab: Tab } | null>(null)
  const tab = choice?.phase === phase ? choice.tab : autoTab

  if (!runId || !viewport) {
    return <Empty>Upload a screenshot to start. The result appears here.</Empty>
  }

  const code = files['App.tsx'] ?? streamingCode
  const tabs: { id: Tab; label: string }[] = [
    { id: 'preview', label: 'Preview' },
    { id: 'overlay', label: 'Overlay' },
    { id: 'diff', label: score ? `Diff · ${Math.round(score.score * 100)}%` : 'Diff' },
    { id: 'original', label: 'Original' },
    { id: 'code', label: 'Code' },
    { id: 'analysis', label: 'Analysis' },
  ]

  return (
    <section>
      <div role="tablist" className="mb-4 flex gap-1 border-b border-slate-200">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setChoice({ phase, tab: t.id })}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${
              tab === t.id
                ? 'border-indigo-600 font-medium text-indigo-700'
                : 'border-transparent text-slate-500 hover:text-slate-700'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'preview' && <Preview runId={runId} viewport={viewport} />}
      {tab === 'overlay' &&
        (render?.hasScreenshot ? (
          <OverlayView runId={runId} viewport={viewport} version={render.seq} />
        ) : (
          <Empty>The overlay appears once the code is rendered.</Empty>
        ))}
      {tab === 'diff' &&
        (score ? (
          <DiffView runId={runId} viewport={viewport} score={score} />
        ) : (
          <Empty>The comparison appears after the render is scored.</Empty>
        ))}
      {tab === 'original' && (
        <img
          src={assetUrl(runId, 'reference.png')}
          alt="Original screenshot at the target viewport"
          className="max-w-full rounded-lg border border-slate-200"
        />
      )}
      {tab === 'code' &&
        (code ? (
          <pre className="max-h-[70vh] overflow-auto rounded-lg bg-slate-950 p-4 text-xs leading-relaxed text-slate-100">
            <code>{code}</code>
            {status === 'running' && !files['App.tsx'] && <span className="animate-pulse">▍</span>}
          </pre>
        ) : (
          <Empty>Code streams here while it's generated.</Empty>
        ))}
      {tab === 'analysis' &&
        (analysis ? (
          <pre className="max-h-[70vh] overflow-auto rounded-lg bg-slate-50 p-4 text-xs">
            {JSON.stringify(analysis, null, 2)}
          </pre>
        ) : (
          <Empty>The design analysis appears after the first step.</Empty>
        ))}
    </section>
  )
}
