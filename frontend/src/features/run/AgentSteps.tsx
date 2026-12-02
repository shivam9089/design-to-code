import type { StepId } from '../../api/runs.ts'
import { useRunStore } from './runStore.ts'
import type { StepStatus } from './runState.ts'

const ORDER: StepId[] = ['analyze', 'generate', 'render', 'evaluate']

const formatCost = (usd: number) => (usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(3)}`)
const formatMs = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

function StatusIcon({ status }: { status: StepStatus }) {
  const base = 'mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold'
  switch (status) {
    case 'done':
      return <span className={`${base} bg-emerald-500 text-white`}>✓</span>
    case 'failed':
      return <span className={`${base} bg-rose-500 text-white`}>!</span>
    case 'running':
      return <span className={`${base} animate-spin border-2 border-indigo-500 border-t-transparent`} />
    default:
      return <span className={`${base} border-2 border-slate-300`} />
  }
}

export function AgentSteps() {
  const { steps, status, model, totalCostUsd, durationMs, error, calls, score } = useRunStore()
  if (status === 'idle') return null

  const tokens = calls.reduce(
    (acc, c) => ({
      input: acc.input + c.usage.input_tokens,
      output: acc.output + c.usage.output_tokens,
      cached: acc.cached + c.usage.cache_read_input_tokens,
    }),
    { input: 0, output: 0, cached: 0 },
  )

  return (
    <section aria-label="Agent steps" className="rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Agent steps</h2>
        {model && <span className="text-xs text-slate-500">{model}</span>}
      </div>

      <ol className="mt-3 space-y-3">
        {ORDER.map((id) => {
          const step = steps[id]
          return (
            <li key={id} className="flex gap-3">
              <StatusIcon status={step.status} />
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline justify-between gap-2">
                  <span className={`text-sm ${step.status === 'pending' ? 'text-slate-400' : ''}`}>
                    {step.label}
                  </span>
                  <span className="shrink-0 text-xs text-slate-400">
                    {step.durationMs !== null && formatMs(step.durationMs)}
                    {step.costUsd > 0 && ` · ${formatCost(step.costUsd)}`}
                  </span>
                </div>
                {step.summary && <p className="truncate text-xs text-slate-500">{step.summary}</p>}
              </div>
            </li>
          )
        })}
      </ol>

      {error && (
        <p role="alert" className="mt-3 rounded-md bg-rose-50 p-2 text-xs text-rose-700">
          {error.message}
        </p>
      )}

      <dl className="mt-4 grid grid-cols-2 gap-y-1 border-t border-slate-100 pt-3 text-xs">
        {score && (
          <>
            <dt className="text-slate-500">Similarity score</dt>
            <dd className="text-right font-semibold text-indigo-700">
              {Math.round(score.score * 100)}%
            </dd>
          </>
        )}
        <dt className="text-slate-500">Cost</dt>
        <dd className="text-right font-medium">{formatCost(totalCostUsd)}</dd>
        <dt className="text-slate-500">Tokens in / out</dt>
        <dd className="text-right">
          {tokens.input.toLocaleString()} / {tokens.output.toLocaleString()}
        </dd>
        <dt className="text-slate-500">Read from cache</dt>
        <dd className="text-right">{tokens.cached.toLocaleString()}</dd>
        {durationMs !== null && (
          <>
            <dt className="text-slate-500">Total time</dt>
            <dd className="text-right">{formatMs(durationMs)}</dd>
          </>
        )}
      </dl>
    </section>
  )
}
