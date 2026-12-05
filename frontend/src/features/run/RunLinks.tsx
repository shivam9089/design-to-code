import { useQuery } from '@tanstack/react-query'
import { fetchRun } from '../../api/runs.ts'
import { useRunStore } from './runStore.ts'

/** Where else this run shows up: its Langfuse trace and, for benchmark runs, the eval. */
export function RunLinks() {
  const runId = useRunStore((s) => s.runId)
  const status = useRunStore((s) => s.status)
  const { data } = useQuery({
    queryKey: ['run', runId, 'links', status],
    queryFn: () => fetchRun(runId!),
    enabled: runId !== null,
  })
  if (!data || (!data.trace_url && !data.run.eval)) return null
  const ev = data.run.eval
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
      {data.trace_url && (
        <a href={data.trace_url} target="_blank" rel="noreferrer" className="underline hover:text-slate-700">
          Trace in Langfuse ↗
        </a>
      )}
      {ev && (
        <a href={`#evals/${ev.eval_id}`} className="underline hover:text-slate-700">
          Benchmark run: {ev.sample} × {ev.variant}
        </a>
      )}
    </p>
  )
}
