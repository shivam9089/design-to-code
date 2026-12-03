import type { Decision } from '../../api/runs.ts'
import { useRunStore } from './runStore.ts'
import { defaultIteration, type IterationState, type StepState, type StepStatus } from './runState.ts'

const formatCost = (usd: number) => (usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(3)}`)
const formatMs = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)
const pct = (v: number) => `${Math.round(v * 100)}%`

function StatusIcon({ status, small = false }: { status: StepStatus; small?: boolean }) {
  const size = small ? 'size-4 text-[9px]' : 'size-5 text-[11px]'
  const base = `mt-0.5 flex ${size} shrink-0 items-center justify-center rounded-full font-bold`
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

function StepRow({ step, small = false }: { step: StepState; small?: boolean }) {
  return (
    <li className="flex gap-2.5">
      <StatusIcon status={step.status} small={small} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <span className={`${small ? 'text-xs' : 'text-sm'} ${step.status === 'pending' ? 'text-slate-400' : ''}`}>
            {step.label}
          </span>
          <span className="shrink-0 text-[11px] text-slate-400">
            {step.durationMs !== null && formatMs(step.durationMs)}
            {step.costUsd > 0 && ` · ${formatCost(step.costUsd)}`}
          </span>
        </div>
        {step.summary && <p className="truncate text-[11px] text-slate-500">{step.summary}</p>}
      </div>
    </li>
  )
}

const DECISION: Record<Decision, { label: string; className: string }> = {
  first: { label: 'first version', className: 'bg-slate-100 text-slate-600' },
  improved: { label: 'improved', className: 'bg-emerald-50 text-emerald-700' },
  regressed: { label: 'worse · reverted', className: 'bg-amber-50 text-amber-700' },
  broken: { label: 'broken · reverted', className: 'bg-rose-50 text-rose-700' },
  no_change: { label: 'no change', className: 'bg-slate-100 text-slate-500' },
  refined: { label: 'your refinement', className: 'bg-violet-50 text-violet-700' },
}

const KIND_LABEL = { generate: 'Generate', patch: 'Patch', refine: 'Refine' } as const

function IterationCard({
  it,
  best,
  selected,
  onSelect,
}: {
  it: IterationState
  best: boolean
  selected: boolean
  onSelect: () => void
}) {
  const viewable = Boolean(it.render?.has_screenshot)
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        disabled={!viewable}
        aria-pressed={selected}
        aria-label={`Iteration ${it.index}`}
        className={`w-full rounded-lg border p-3 text-left transition ${
          selected ? 'border-indigo-500 ring-1 ring-indigo-500' : 'border-slate-200'
        } ${viewable ? 'hover:border-indigo-300' : 'cursor-default'}`}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold">
            #{it.index} · {KIND_LABEL[it.kind]}
            {best && <span className="ml-1.5 text-amber-500" title="Best version">★ best</span>}
          </span>
          <span className="flex items-center gap-1.5">
            {it.decision && (
              <span className={`rounded px-1.5 py-0.5 text-[10px] ${DECISION[it.decision].className}`}>
                {DECISION[it.decision].label}
              </span>
            )}
            {it.score && (
              <span className="text-sm font-semibold tabular-nums text-indigo-700">{pct(it.score.score)}</span>
            )}
          </span>
        </div>
        {it.targets.length > 0 && (
          <p className="mt-1 truncate text-[11px] text-slate-500" title={it.targets.join(' · ')}>
            {it.kind === 'refine' ? '' : 'Fixing: '}
            {it.targets.join(' · ')}
          </p>
        )}
        <ol className="mt-2 space-y-1.5">
          {it.steps.map((s, i) => (
            <StepRow key={`${s.id}-${i}`} step={s} small />
          ))}
        </ol>
      </button>
    </li>
  )
}

export function AgentSteps() {
  const state = useRunStore()
  const { steps, status, model, totalCostUsd, durationMs, error, calls, iterations, limits } = state
  const { bestIteration, bestScore, stopReason, selectedIteration, selectIteration } = state
  if (status === 'idle') return null

  const shown = selectedIteration ?? defaultIteration(state)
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
        <h2 className="text-sm font-semibold">Agent</h2>
        {model && <span className="text-xs text-slate-500">{model}</span>}
      </div>

      <ol className="mt-3 space-y-3">
        <StepRow step={steps.analyze} />
        {steps.clarify.status !== 'pending' && <StepRow step={steps.clarify} />}
        {steps.extract_tokens.status !== 'pending' && <StepRow step={steps.extract_tokens} />}
        {steps.retrieve.status !== 'pending' && <StepRow step={steps.retrieve} />}
      </ol>

      {iterations.length > 0 && (
        <>
          <div className="mt-4 flex items-baseline justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Iterations</h3>
            {limits && (
              <span className="text-[11px] text-slate-400">
                max {limits.max_iterations} · target {pct(limits.target_score)}
              </span>
            )}
          </div>
          <ol aria-label="Iteration timeline" className="mt-2 space-y-2">
            {iterations.map((it) => (
              <IterationCard
                key={it.index}
                it={it}
                best={it.index === bestIteration}
                selected={it.index === shown}
                onSelect={() => selectIteration(it.index)}
              />
            ))}
          </ol>
          {selectedIteration !== null && (
            <button
              type="button"
              onClick={() => selectIteration(null)}
              className="mt-2 text-[11px] text-indigo-600 hover:underline"
            >
              {status === 'running' ? 'Follow the latest iteration' : 'Show the best version'}
            </button>
          )}
        </>
      )}

      {steps.finalize.status !== 'pending' && (
        <ol className="mt-4 space-y-3">
          <StepRow step={steps.finalize} />
          {steps.review.status !== 'pending' && <StepRow step={steps.review} />}
        </ol>
      )}

      {status === 'awaiting_user' && (
        <p className="mt-3 rounded-md bg-violet-50 p-2 text-xs text-violet-800" role="status">
          Paused: waiting for you {state.pending?.kind === 'clarify' ? 'to answer the questions' : 'to review the result'}.
        </p>
      )}
      {stopReason && status !== 'running' && (
        <p className="mt-3 rounded-md bg-slate-50 p-2 text-xs text-slate-600">Stopped: {stopReason}</p>
      )}
      {error && (
        <p role="alert" className="mt-3 rounded-md bg-rose-50 p-2 text-xs text-rose-700">
          {error.message}
        </p>
      )}

      <dl className="mt-4 grid grid-cols-2 gap-y-1 border-t border-slate-100 pt-3 text-xs">
        {bestScore !== null && (
          <>
            <dt className="text-slate-500">Best score</dt>
            <dd className="text-right font-semibold text-indigo-700">
              {pct(bestScore)}
              {bestIteration !== null && <span className="font-normal text-slate-400"> (#{bestIteration})</span>}
            </dd>
          </>
        )}
        <dt className="text-slate-500">Cost</dt>
        <dd className="text-right font-medium">{formatCost(totalCostUsd)}</dd>
        <dt className="text-slate-500">LLM calls</dt>
        <dd className="text-right">{calls.length}</dd>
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
