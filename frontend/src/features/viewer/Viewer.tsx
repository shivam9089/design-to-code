import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { assetUrl, fetchRenderHtml, iterationAsset, type Viewport } from '../../api/runs.ts'
import { RegionSelector } from '../hitl/RegionSelector.tsx'
import { useRunStore } from '../run/runStore.ts'
import { defaultIteration, type IterationState } from '../run/runState.ts'
import { DiffView, OverlayView } from './Compare.tsx'
import { ContextView } from './ContextView.tsx'
import { TokensView } from './TokensView.tsx'
import { useFitScale } from './useFitScale.ts'

type Tab = 'preview' | 'overlay' | 'diff' | 'original' | 'code' | 'context' | 'analysis'

function Preview({ runId, viewport, it }: { runId: string; viewport: Viewport; it: IterationState }) {
  const render = it.render
  const refining = useRunStore((s) => s.refining)
  const region = useRunStore((s) => s.region)
  const setRegion = useRunStore((s) => s.setRegion)
  const { ref, scale } = useFitScale(viewport)
  const { data: html, error } = useQuery({
    queryKey: ['render-html', runId, it.index, render?.seq],
    queryFn: () => fetchRenderHtml(runId, it.index),
    enabled: Boolean(render?.has_screenshot),
  })

  if (!render) return <Empty>The preview appears once the code is rendered.</Empty>
  if (!render.has_screenshot) {
    return (
      <ErrorList
        title="This version did not build"
        items={render.build_errors.map((e) => `${e.file ?? ''}${e.line ? `:${e.line}` : ''} ${e.message}`)}
      />
    )
  }
  if (error) return <Empty>{(error as Error).message}</Empty>

  return (
    <div className="space-y-3">
      {render.console_errors.length > 0 && (
        <ErrorList title="Runtime errors in the preview" items={render.console_errors} />
      )}
      <div ref={ref} className="w-full">
        <div
          className={`relative overflow-hidden rounded-lg border bg-white ${refining ? 'border-violet-400 ring-2 ring-violet-200' : 'border-slate-200'}`}
          style={{ width: viewport.width * scale, height: viewport.height * scale }}
        >
          {refining && <RegionSelector region={region} onChange={setRegion} />}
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
  const state = useRunStore()
  const { runId, viewport, streamingCode, analysis, retrieved, tokens, status, iterations, selectedIteration, bestIteration } =
    state
  const shownIndex = selectedIteration ?? defaultIteration(state)
  const it = shownIndex !== null ? iterations[shownIndex] : undefined

  // Follow the run automatically (code while the first version streams, then preview, and
  // the diff once a patch is scored), but keep the user's own tab until the next phase.
  const streaming = streamingCode.length > 0 && iterations.length <= 1 && !iterations[0]?.files
  const phase = `${runId}:${shownIndex}:${it?.score ? 'scored' : it?.render ? 'rendered' : streaming ? 'streaming' : 'waiting'}`
  const autoTab: Tab = streaming ? 'code' : it?.score && it.index > 0 ? 'diff' : 'preview'
  const [choice, setChoice] = useState<{ phase: string; tab: Tab } | null>(null)
  const refining = state.refining
  // Refining a region happens on the preview of the version being reviewed.
  const tab = refining ? 'preview' : choice?.phase === phase ? choice.tab : autoTab

  if (!runId || !viewport) {
    return <Empty>Upload a screenshot to start. The result appears here.</Empty>
  }

  const code = it?.files?.['App.tsx'] ?? (shownIndex === 0 || shownIndex === null ? streamingCode : '')
  const score = it?.score ?? null
  const tabs: { id: Tab; label: string }[] = [
    { id: 'preview', label: 'Preview' },
    { id: 'overlay', label: 'Overlay' },
    { id: 'diff', label: score ? `Diff · ${Math.round(score.score * 100)}%` : 'Diff' },
    { id: 'original', label: 'Original' },
    { id: 'code', label: 'Code' },
    { id: 'context', label: retrieved ? `Context · ${retrieved.components.length}` : 'Context' },
    { id: 'analysis', label: 'Analysis' },
  ]

  return (
    <section>
      <div className="mb-4 flex items-end justify-between gap-4 border-b border-slate-200">
        <div role="tablist" className="flex gap-1">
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
        {it && (
          <span className="pb-2 text-xs text-slate-500" data-testid="shown-iteration">
            Iteration #{it.index}
            {it.index === bestIteration && status !== 'running' && ' · best'}
          </span>
        )}
      </div>

      {tab === 'preview' &&
        (it ? <Preview runId={runId} viewport={viewport} it={it} /> : <Empty>The preview appears once the code is rendered.</Empty>)}
      {tab === 'overlay' &&
        (it?.render?.has_screenshot ? (
          <OverlayView
            runId={runId}
            viewport={viewport}
            renderAsset={iterationAsset(it.index, 'render.png')}
            version={it.render.seq}
          />
        ) : (
          <Empty>The overlay appears once the code is rendered.</Empty>
        ))}
      {tab === 'diff' &&
        (it && score ? (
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
            {status === 'running' && streaming && <span className="animate-pulse">▍</span>}
          </pre>
        ) : (
          <Empty>Code streams here while it's generated.</Empty>
        ))}
      {tab === 'context' && (
        <div className="space-y-8">
          {tokens && <TokensView tokens={tokens} usage={score?.token_usage} />}
          {retrieved ? (
            <ContextView retrieved={retrieved} />
          ) : retrieved === null ? (
            <Empty>No knowledge base for this run, so the code uses plain Tailwind (no component docs).</Empty>
          ) : (
            <Empty>Retrieved component docs appear after the analysis.</Empty>
          )}
        </div>
      )}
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
