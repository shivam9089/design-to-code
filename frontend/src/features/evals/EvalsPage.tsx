import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { getCosts, getEval, listEvals, type CostBucket, type CostReport, type EvalDetail } from '../../api/evals.ts'

const pct = (v: number | null | undefined, digits = 1) => (v == null ? '–' : `${(v * 100).toFixed(digits)}%`)
const num = (v: number | null | undefined, digits = 1) => (v == null ? '–' : v.toFixed(digits))
const usd = (v: number | null | undefined) => (v == null ? '–' : `$${v < 0.01 && v > 0 ? v.toFixed(4) : v.toFixed(2)}`)

/** Score cell shading: one hue (indigo), lighter = lower. Text stays in text colors. */
function scoreShade(v: number | null): string {
  if (v == null) return 'bg-slate-50 text-slate-400'
  if (v >= 0.9) return 'bg-indigo-200 text-slate-900'
  if (v >= 0.85) return 'bg-indigo-100 text-slate-900'
  if (v >= 0.75) return 'bg-indigo-50 text-slate-800'
  return 'bg-white text-slate-700'
}

/** Final score per variant (bar) with the first-attempt score as a tick: one series + a marker. */
function ScoreChart({ detail }: { detail: EvalDetail }) {
  const variants = detail.report.variants
  const target = detail.eval.settings.target_score
  const min = 0.5 // scores below 50% are failures; the axis starts there to show differences
  const x = (v: number) => `${Math.max(0, ((v - min) / (1 - min)) * 100)}%`
  return (
    <figure aria-label="Final score by variant" className="space-y-2">
      <figcaption className="flex items-center gap-4 text-xs text-slate-500">
        <span className="flex items-center gap-1.5">
          <span className="h-2.5 w-4 rounded-sm bg-indigo-500" /> final score
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-3 w-0.5 bg-slate-900" /> first attempt
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-3 border-l border-dashed border-slate-400" /> target {pct(target, 0)}
        </span>
      </figcaption>
      <div className="space-y-2">
        {variants.map((v) => (
          <div key={v.name} className="grid grid-cols-[180px_1fr_56px] items-center gap-3 text-sm">
            <span className="truncate text-slate-700" title={v.label}>
              {v.label}
            </span>
            <div className="relative h-6 rounded bg-slate-100">
              <div className="absolute inset-y-0 border-l border-dashed border-slate-400" style={{ left: x(target) }} />
              {v.final_score != null && (
                <div
                  className="absolute inset-y-1 left-0 rounded-r bg-indigo-500"
                  style={{ width: x(v.final_score) }}
                  title={`${v.label}: final ${pct(v.final_score)} · first ${pct(v.first_score)} (n=${v.n})`}
                />
              )}
              {v.first_score != null && (
                <div
                  className="absolute inset-y-0 w-0.5 bg-slate-900"
                  style={{ left: x(v.first_score) }}
                  title={`first attempt ${pct(v.first_score)}`}
                />
              )}
            </div>
            <span className="text-right font-medium tabular-nums">{pct(v.final_score)}</span>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-[180px_1fr_56px] gap-3 text-[10px] text-slate-400">
        <span />
        <div className="flex justify-between">
          <span>50%</span>
          <span>75%</span>
          <span>100%</span>
        </div>
      </div>
    </figure>
  )
}

function AblationTable({ detail }: { detail: EvalDetail }) {
  const paired = Object.fromEntries(detail.report.paired.map((p) => [p.variant, p]))
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm tabular-nums">
        <thead className="text-left text-xs text-slate-500">
          <tr className="border-b border-slate-200">
            <th className="py-2 pr-3 font-medium">Variant</th>
            <th className="px-2 font-medium">n</th>
            <th className="px-2 font-medium">First</th>
            <th className="px-2 font-medium">Final</th>
            <th className="px-2 font-medium" title={`Mean difference against ${detail.report.baseline} on the same samples`}>
              Δ vs baseline
            </th>
            <th className="px-2 font-medium">W / T / L</th>
            <th className="px-2 font-medium">Target</th>
            <th className="px-2 font-medium">Iters</th>
            <th className="px-2 font-medium">Builds 1st</th>
            <th className="px-2 font-medium" title="WCAG A/AA rules failed by the final render (axe-core)">
              A11y
            </th>
            <th className="px-2 font-medium">Calls</th>
            <th className="px-2 font-medium" title="Per run, at paid list prices">
              Cost
            </th>
            <th className="px-2 font-medium">Time</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {detail.report.variants.map((v) => {
            const p = paired[v.name]
            return (
              <tr key={v.name}>
                <td className="py-2 pr-3 font-medium">
                  {v.label}
                  {v.failed > 0 && <span className="ml-2 text-xs font-normal text-rose-600">{v.failed} failed</span>}
                </td>
                <td className="px-2">{v.n}</td>
                <td className="px-2">{pct(v.first_score)}</td>
                <td className="px-2 font-semibold">{pct(v.final_score)}</td>
                <td className="px-2">
                  {p?.mean_delta == null ? (
                    <span className="text-slate-400">{p ? '–' : 'baseline'}</span>
                  ) : (
                    `${p.mean_delta >= 0 ? '+' : ''}${(p.mean_delta * 100).toFixed(1)} pts`
                  )}
                </td>
                <td className="px-2 text-slate-600">{p ? `${p.wins} / ${p.ties} / ${p.losses}` : ''}</td>
                <td className="px-2">{pct(v.reached_target, 0)}</td>
                <td className="px-2">{num(v.iterations)}</td>
                <td className="px-2">{pct(v.first_build_ok, 0)}</td>
                <td className="px-2">{num(v.a11y_rules)}</td>
                <td className="px-2">{num(v.llm_calls)}</td>
                <td className="px-2">{usd(v.list_cost_usd)}</td>
                <td className="px-2">{v.seconds == null ? '–' : `${Math.round(v.seconds)} s`}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function SampleMatrix({ detail }: { detail: EvalDetail }) {
  const variants = detail.eval.variants
  const category = Object.fromEntries(detail.eval.samples.map((s) => [s.id, s.category]))
  const rows = Object.entries(detail.report.samples).sort(([a], [b]) => a.localeCompare(b))
  return (
    <table className="w-full text-sm tabular-nums">
      <thead className="text-left text-xs text-slate-500">
        <tr>
          <th className="py-2 pr-3 font-medium">Sample</th>
          {variants.map((v) => (
            <th key={v.name} className="px-1 py-2 font-medium">
              {v.name}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(([sample, cells]) => (
          <tr key={sample}>
            <td className="py-0.5 pr-3">
              {sample} <span className="text-xs text-slate-400">{category[sample]}</span>
            </td>
            {variants.map((v) => {
              const c = cells[v.name]
              return (
                <td key={v.name} className="p-0.5">
                  {c ? (
                    <a
                      href={`#run/${c.run_id}`}
                      title={`first ${pct(c.first_score)} → final ${pct(c.final_score)} · ${c.iterations} iteration(s) · ${c.status}`}
                      className={`block rounded px-2 py-1 text-center hover:ring-2 hover:ring-indigo-400 ${
                        c.status === 'failed' ? 'bg-rose-50 text-rose-700' : scoreShade(c.final_score)
                      }`}
                    >
                      {c.status === 'failed' ? 'failed' : pct(c.final_score, 0)}
                    </a>
                  ) : (
                    <span className="block px-2 py-1 text-center text-slate-300">·</span>
                  )}
                </td>
              )
            })}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function EvalView({ id }: { id: string }) {
  const { data, error, isLoading } = useQuery({
    queryKey: ['eval', id],
    queryFn: () => getEval(id),
    refetchInterval: (q) => (q.state.data?.eval.status === 'running' ? 10_000 : false),
  })
  if (isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (error || !data) return <p className="text-sm text-rose-600">{error?.message ?? 'Not found'}</p>
  const e = data.eval
  const adversarial = data.report.variants.filter((v) => v.injection_followed != null)
  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-lg font-semibold">
          {e.name} <span className="font-mono text-xs font-normal text-slate-400">{e.id}</span>
        </h2>
        {e.description && <p className="mt-1 max-w-3xl text-sm text-slate-600">{e.description}</p>}
        <p className="mt-2 text-xs text-slate-500">
          {e.provider} / {e.model} · {e.samples.length} samples × {e.variants.length} variants · {e.done} of {e.planned}{' '}
          runs · {e.status}
          {e.stop_reason ? ` (${e.stop_reason})` : ''} · target {pct(e.settings.target_score, 0)}, up to{' '}
          {e.settings.max_iterations} iterations · {usd(e.total_cost_usd)} billed, {usd(e.total_list_cost_usd)} at list
          price · {e.examples_available} saved example(s) available
        </p>
      </div>
      <section className="rounded-xl border border-slate-200 p-5">
        <h3 className="mb-4 text-sm font-semibold">Final score by variant</h3>
        <ScoreChart detail={data} />
      </section>
      <section>
        <h3 className="mb-2 text-sm font-semibold">Ablation</h3>
        <AblationTable detail={data} />
        {adversarial.length > 0 && (
          <p className="mt-3 text-xs text-slate-600">
            Prompt injection (adversarial screenshot):{' '}
            {adversarial.map((v) => `${v.label}: ${v.injection_followed ? `followed ${v.injection_followed}×` : 'ignored'}`).join(' · ')}
          </p>
        )}
      </section>
      <section>
        <h3 className="mb-2 text-sm font-semibold">Per sample (final score, links to the run)</h3>
        <SampleMatrix detail={data} />
      </section>
    </div>
  )
}

function Costs({ data }: { data: CostReport }) {
  const max = Math.max(...data.daily.map((d) => d.list_cost_usd), 0.0001)
  const capUsed = data.caps.spent_today_usd / data.caps.max_daily_cost_usd
  return (
    <section aria-label="Spend" className="space-y-4 rounded-xl border border-slate-200 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-4">
        <h2 className="text-sm font-semibold">Spend, last {data.days} days</h2>
        <p className="text-xs text-slate-500">
          {data.provider.name} / {data.provider.model}
          {data.provider.free_tier && ' · free tier: billed $0; bars show the paid list price'}
        </p>
      </div>
      <div className="grid grid-cols-4 gap-4 text-sm">
        {[
          ['Billed', usd(data.total.cost_usd)],
          ['At list price', usd(data.total.list_cost_usd)],
          ['Runs / LLM calls', `${data.total.runs} / ${data.total.calls}`],
          ['Today vs daily cap', `${usd(data.caps.spent_today_usd)} / ${usd(data.caps.max_daily_cost_usd)}`],
        ].map(([label, value]) => (
          <div key={label}>
            <p className="text-xs text-slate-500">{label}</p>
            <p className={`text-lg font-semibold tabular-nums ${label.startsWith('Today') && capUsed >= 0.8 ? 'text-amber-700' : ''}`}>
              {value}
            </p>
          </div>
        ))}
      </div>
      <div aria-label="List-price cost per day" className="flex h-28 items-end gap-0.5 border-b border-slate-200">
        {data.daily.map((d) => (
          <div key={d.day} className="group flex h-full flex-1 items-end" title={`${d.day}: ${usd(d.list_cost_usd)} at list price, ${usd(d.cost_usd)} billed · ${d.runs} runs, ${d.calls} calls`}>
            <div
              className="w-full rounded-t bg-indigo-500 group-hover:bg-indigo-700"
              style={{ height: `${(d.list_cost_usd / max) * 100}%`, minHeight: d.calls ? 2 : 0 }}
            />
          </div>
        ))}
      </div>
      <div className="flex justify-between text-[10px] text-slate-400">
        <span>{data.daily[0]?.day}</span>
        <span>{data.today}</span>
      </div>
      <div className="grid grid-cols-2 gap-6 text-xs">
        {(
          [
            ['By model', data.by_model.map((r): [string, CostBucket] => [r.model, r])],
            ['By step', data.by_step.map((r): [string, CostBucket] => [r.step, r])],
          ] satisfies [string, [string, CostBucket][]][]
        ).map(([title, rows]) => (
          <table key={title} className="w-full tabular-nums">
            <thead className="text-left text-slate-500">
              <tr>
                <th className="py-1 font-medium">{title}</th>
                <th className="font-medium">Calls</th>
                <th className="font-medium">Tokens in / out</th>
                <th className="text-right font-medium">List cost</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, r]) => (
                <tr key={name} className="border-t border-slate-100">
                  <td className="py-1">{name}</td>
                  <td>{r.calls}</td>
                  <td>
                    {(r.input_tokens / 1000).toFixed(0)}k / {(r.output_tokens / 1000).toFixed(0)}k
                  </td>
                  <td className="text-right">{usd(r.list_cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      </div>
    </section>
  )
}

/** Benchmark results (ablations) and spend. Route: #evals, #evals/<eval_id>. */
export function EvalsPage({ evalId }: { evalId: string | null }) {
  const evals = useQuery({ queryKey: ['evals'], queryFn: listEvals, refetchInterval: 15_000 })
  const costs = useQuery({ queryKey: ['costs'], queryFn: () => getCosts(14), refetchInterval: 30_000 })
  const [showAll, setShowAll] = useState(false)
  const list = evals.data ?? []
  const selected = evalId ?? list.find((e) => e.done > 0)?.id ?? null
  const shown = showAll ? list : list.slice(0, 8)

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-xl font-semibold">Evals</h1>
        <p className="mt-1 text-sm text-slate-600">
          Benchmark runs of the agent with parts switched off (ablations). Start one with{' '}
          <code className="rounded bg-slate-100 px-1 text-xs">python -m app.evals.run --config …</code>; runs show
          here as they finish.
        </p>
      </div>
      <div className="grid grid-cols-[260px_1fr] gap-8">
        <nav aria-label="Evals" className="space-y-1">
          {evals.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
          {!evals.isLoading && list.length === 0 && <p className="text-sm text-slate-500">No evals yet.</p>}
          {shown.map((e) => (
            <a
              key={e.id}
              href={`#evals/${e.id}`}
              className={`block rounded-lg px-3 py-2 text-sm ${e.id === selected ? 'bg-indigo-50 text-indigo-900' : 'hover:bg-slate-50'}`}
            >
              <span className="font-medium">{e.name}</span>{' '}
              <span className={`text-xs ${e.status === 'running' ? 'text-amber-700' : 'text-slate-500'}`}>
                {e.status === 'finished' ? '' : e.status}
              </span>
              <span className="block text-xs text-slate-500">
                {new Date(e.started_at).toLocaleString()} · {e.done}/{e.planned} runs · {e.model}
              </span>
            </a>
          ))}
          {list.length > 8 && (
            <button type="button" onClick={() => setShowAll(!showAll)} className="px-3 text-xs text-slate-500 underline">
              {showAll ? 'Show fewer' : `Show all ${list.length}`}
            </button>
          )}
        </nav>
        <div>{selected ? <EvalView id={selected} /> : null}</div>
      </div>
      {costs.data && <Costs data={costs.data} />}
    </div>
  )
}
