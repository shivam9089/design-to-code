import { useState } from 'react'
import {
  assetUrl,
  iterationAsset,
  type CritiqueIssue,
  type DiffRegion,
  type ScoreData,
  type Viewport,
} from '../../api/runs.ts'
import { useFitScale } from './useFitScale.ts'

type Mode = 'fade' | 'swipe'

/** Original and render stacked at the same scale: fade between them, or swipe a divider. */
export function OverlayView({
  runId,
  viewport,
  renderAsset,
  version,
}: {
  runId: string
  viewport: Viewport
  renderAsset: string
  version: number
}) {
  const { ref, scale } = useFitScale(viewport)
  const [mode, setMode] = useState<Mode>('swipe')
  const [value, setValue] = useState(50)
  const width = viewport.width * scale
  const height = viewport.height * scale

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <div role="radiogroup" aria-label="Overlay mode" className="flex rounded-md border border-slate-200 p-0.5">
          {(['swipe', 'fade'] as const).map((m) => (
            <button
              key={m}
              role="radio"
              aria-checked={mode === m}
              onClick={() => setMode(m)}
              className={`rounded px-2.5 py-1 text-xs capitalize ${
                mode === m ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100'
              }`}
            >
              {m}
            </button>
          ))}
        </div>
        <label className="flex flex-1 items-center gap-2 text-xs text-slate-500">
          <span>Original</span>
          <input
            type="range"
            min={0}
            max={100}
            value={value}
            onChange={(e) => setValue(Number(e.target.value))}
            aria-label={mode === 'swipe' ? 'Divider position' : 'Render opacity'}
            className="flex-1 accent-indigo-600"
          />
          <span>Render</span>
        </label>
      </div>

      <div ref={ref} className="w-full">
        <div
          className="relative overflow-hidden rounded-lg border border-slate-200 bg-white"
          style={{ width, height }}
        >
          <img
            src={assetUrl(runId, 'reference.png')}
            alt="Original"
            className="absolute inset-0 size-full"
            draggable={false}
          />
          <img
            src={assetUrl(runId, renderAsset, version)}
            alt="Render"
            className="absolute inset-0 size-full"
            draggable={false}
            style={
              mode === 'fade'
                ? { opacity: value / 100 }
                : { clipPath: `inset(0 0 0 ${100 - value}%)` }
            }
          />
          {mode === 'swipe' && (
            <div
              aria-hidden
              className="pointer-events-none absolute inset-y-0 w-0.5 bg-indigo-500 shadow"
              style={{ left: `${100 - value}%` }}
            />
          )}
        </div>
      </div>
      <p className="text-xs text-slate-400">
        {mode === 'swipe'
          ? 'Left of the line: original. Right: render. Drag the slider to move the line.'
          : 'Slide toward Render to fade the render in over the original.'}
      </p>
    </div>
  )
}

const SEVERITY_STYLE: Record<DiffRegion['severity'], string> = {
  high: 'border-rose-500 bg-rose-500/10',
  medium: 'border-amber-500 bg-amber-500/10',
  low: 'border-sky-500 bg-sky-500/10',
}

const pct = (v: number) => `${Math.round(v * 100)}%`

function Metric({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums">{value}</dd>
      <p className="text-[11px] text-slate-400">{hint}</p>
    </div>
  )
}

const weightsHint = (w: Record<string, number>) =>
  Object.entries(w)
    .map(([k, v]) => `${k} ${Math.round(v * 100)}%`)
    .join(' · ')

function IssueList({
  issues,
  active,
  onHover,
}: {
  issues: CritiqueIssue[]
  active: number | null
  onHover: (i: number | null) => void
}) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
        Critique: what still differs
      </h3>
      <ol className="space-y-2">
        {issues.map((issue, i) => (
          <li
            key={i}
            onMouseEnter={() => onHover(i)}
            onMouseLeave={() => onHover(null)}
            className={`rounded-lg border p-3 text-xs ${
              active === i ? 'border-indigo-400 bg-indigo-50/50' : 'border-slate-200'
            }`}
          >
            <div className="flex items-center gap-2">
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-medium capitalize ${
                  issue.severity === 'high'
                    ? 'bg-rose-100 text-rose-700'
                    : issue.severity === 'medium'
                      ? 'bg-amber-100 text-amber-700'
                      : 'bg-sky-100 text-sky-700'
                }`}
              >
                {issue.severity}
              </span>
              <span className="font-medium text-slate-800">{issue.title}</span>
              <span className="text-slate-400">{issue.category}</span>
            </div>
            <p className="mt-1 text-slate-600">
              <span className="text-slate-400">Render:</span> {issue.observed}{' '}
              <span className="text-slate-400">Original:</span> {issue.expected}
            </p>
            <p className="mt-0.5 font-mono text-[11px] text-indigo-700">→ {issue.fix}</p>
          </li>
        ))}
      </ol>
    </div>
  )
}

/** Heatmap of differing pixels, with the worst regions boxed and numbered. */
export function DiffView({
  runId,
  viewport,
  score,
}: {
  runId: string
  viewport: Viewport
  score: ScoreData & { seq: number }
}) {
  const { ref, scale } = useFitScale(viewport)
  const [active, setActive] = useState<number | null>(null)
  const [activeIssue, setActiveIssue] = useState<number | null>(null)
  const issue = activeIssue !== null ? score.issues[activeIssue] : null

  return (
    <div className="space-y-4">
      <dl className={`grid gap-3 ${score.critique_score !== null ? 'grid-cols-4' : 'grid-cols-3'}`}>
        <Metric label="Similarity score" value={pct(score.score)} hint={weightsHint(score.weights)} />
        <Metric label="Perceptual (SSIM)" value={score.ssim.toFixed(2)} hint="Structure and contrast" />
        <Metric label="Pixel match" value={pct(score.pixel_score)} hint="Anti-aliasing ignored" />
        {score.critique_score !== null && (
          <Metric label="LLM critique" value={pct(score.critique_score)} hint="Visual review" />
        )}
      </dl>
      {score.summary && <p className="text-sm text-slate-600">{score.summary}</p>}

      {score.size_mismatch && (
        <p className="rounded-md bg-amber-50 p-2 text-xs text-amber-800">
          The render was {score.size_mismatch.render.join('×')} px and was fitted to the original's{' '}
          {score.size_mismatch.original.join('×')} px before comparing.
        </p>
      )}

      <div ref={ref} className="w-full">
        <div
          className="relative overflow-hidden rounded-lg border border-slate-200"
          style={{ width: viewport.width * scale, height: viewport.height * scale }}
        >
          <img
            src={assetUrl(runId, iterationAsset(score.iteration, 'diff.png'), score.seq)}
            alt="Difference heatmap"
            className="absolute inset-0 size-full"
          />
          {score.regions.map((r, i) => (
            <div
              key={i}
              data-testid="diff-region"
              onMouseEnter={() => setActive(i)}
              onMouseLeave={() => setActive(null)}
              className={`absolute border-2 ${SEVERITY_STYLE[r.severity]} ${
                active === i ? 'ring-2 ring-indigo-500' : ''
              }`}
              style={{ left: r.x * scale, top: r.y * scale, width: r.width * scale, height: r.height * scale }}
            >
              <span className="absolute left-0 top-0 bg-slate-900 px-1 text-[10px] font-semibold text-white">
                {i + 1}
              </span>
            </div>
          ))}
          {issue && (
            <div
              data-testid="issue-region"
              className="pointer-events-none absolute border-2 border-dashed border-indigo-600 bg-indigo-500/15"
              style={{
                left: issue.region.x * viewport.width * scale,
                top: issue.region.y * viewport.height * scale,
                width: issue.region.width * viewport.width * scale,
                height: issue.region.height * viewport.height * scale,
              }}
            />
          )}
        </div>
      </div>

      {score.issues.length > 0 && (
        <IssueList issues={score.issues} active={activeIssue} onHover={setActiveIssue} />
      )}

      <div className="flex flex-wrap gap-4 text-xs text-slate-500">
        <span><span className="mr-1 inline-block size-2.5 bg-red-500" />Render darker than original</span>
        <span><span className="mr-1 inline-block size-2.5 bg-blue-500" />Render lighter</span>
        <span><span className="mr-1 inline-block size-2.5 bg-yellow-300" />Anti-aliasing (not counted)</span>
      </div>

      {score.regions.length > 0 ? (
        <details>
          <summary className="cursor-pointer text-xs font-medium text-slate-600">
            Pixel-diff regions ({score.regions.length})
          </summary>
        <table className="w-full text-left text-xs">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 font-medium">#</th>
              <th className="font-medium">Area (x, y, w×h)</th>
              <th className="font-medium">Pixels differing</th>
              <th className="font-medium">SSIM</th>
              <th className="font-medium">Severity</th>
            </tr>
          </thead>
          <tbody>
            {score.regions.map((r, i) => (
              <tr
                key={i}
                onMouseEnter={() => setActive(i)}
                onMouseLeave={() => setActive(null)}
                className={`border-t border-slate-100 ${active === i ? 'bg-indigo-50' : ''}`}
              >
                <td className="py-1 font-semibold">{i + 1}</td>
                <td className="tabular-nums">
                  {r.x}, {r.y}, {r.width}×{r.height}
                </td>
                <td className="tabular-nums">{pct(r.pixel_mismatch)}</td>
                <td className="tabular-nums">{r.ssim.toFixed(2)}</td>
                <td className="capitalize">{r.severity}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </details>
      ) : (
        <p className="text-sm text-emerald-700">No region differs noticeably from the original.</p>
      )}
    </div>
  )
}
