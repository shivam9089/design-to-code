import { useMutation, useQuery } from '@tanstack/react-query'
import { listRecordings, recordingAssetUrl, replayRecording, type Recording } from '../../api/demo.ts'

const pct = (v: number | null) => (v === null ? '–' : `${(v * 100).toFixed(0)}%`)

/** Recorded runs a visitor can watch: same UI as a live run, no LLM calls, no key needed. */
export function RecordingsGallery({ onStart, compact = false }: { onStart: (runId: string) => void; compact?: boolean }) {
  const { data: recordings } = useQuery({ queryKey: ['recordings'], queryFn: listRecordings })
  const replay = useMutation({
    mutationFn: (slug: string) => replayRecording(slug),
    onSuccess: (res) => onStart(res.run_id),
  })
  if (!recordings?.length) return null

  return (
    <section aria-labelledby="recordings-title" className="space-y-3">
      <div>
        <h2 id="recordings-title" className="font-semibold">
          Watch the agent work
        </h2>
        <p className="text-sm text-slate-500">
          Recorded runs, replayed step by step: analysis, streaming code, renders, visual diffs and fixes.
        </p>
      </div>
      {replay.error && (
        <p role="alert" className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">
          {replay.error.message}
        </p>
      )}
      <ul className={`grid gap-4 ${compact ? 'sm:grid-cols-2' : 'sm:grid-cols-2 xl:grid-cols-3'}`}>
        {recordings.map((r) => (
          <li key={r.slug}>
            <Card recording={r} busy={replay.isPending && replay.variables === r.slug} onPlay={() => replay.mutate(r.slug)} />
          </li>
        ))}
      </ul>
    </section>
  )
}

function Card({ recording: r, busy, onPlay }: { recording: Recording; busy: boolean; onPlay: () => void }) {
  const improved = r.first_score !== null && r.score !== null && r.score - r.first_score >= 0.005
  return (
    <button
      type="button"
      onClick={onPlay}
      disabled={busy}
      className="group flex h-full w-full flex-col overflow-hidden rounded-xl border border-slate-200 text-left transition hover:border-indigo-300 hover:shadow-sm disabled:opacity-60"
    >
      <div className="h-36 w-full overflow-hidden border-b border-slate-100 bg-slate-50">
        <img
          src={recordingAssetUrl(r.slug, 'reference.png')}
          alt=""
          loading="lazy"
          className="w-full object-cover object-top transition group-hover:scale-[1.02]"
        />
      </div>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <span className="font-medium text-slate-800">{r.title}</span>
        <span className="text-xs text-slate-500">{r.description}</span>
        <span className="mt-auto flex flex-wrap gap-x-3 pt-2 text-xs text-slate-500">
          <span>
            Score{' '}
            <span className="font-medium text-slate-700">
              {improved ? `${pct(r.first_score)} → ${pct(r.score)}` : pct(r.score)}
            </span>
          </span>
          <span>
            {r.iterations} iteration{r.iterations === 1 ? '' : 's'}
          </span>
          <span>{r.model}</span>
        </span>
        <span className="pt-1 text-sm font-medium text-indigo-700">{busy ? 'Starting…' : '▶ Watch replay'}</span>
      </div>
    </button>
  )
}
