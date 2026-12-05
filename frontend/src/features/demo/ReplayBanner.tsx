import { useRunStore } from '../run/runStore.ts'

/** Says plainly what the visitor is watching: a recording, or a run on their own key. */
export function ReplayBanner() {
  const replay = useRunStore((s) => s.replay)
  const byok = useRunStore((s) => s.byok)
  const model = useRunStore((s) => s.model)
  const status = useRunStore((s) => s.status)
  const reset = useRunStore((s) => s.reset)

  if (byok) {
    return (
      <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
        Live run on your own key ({model}). Its cost is billed to your account; nothing is saved as an example.
      </p>
    )
  }
  if (!replay) return null
  const recorded = new Date(replay.recorded_at).toLocaleDateString(undefined, { dateStyle: 'medium' })
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-indigo-50 px-3 py-2 text-sm text-indigo-900">
      <span>
        <span className="font-medium">Replay:</span> {replay.title} · recorded {recorded} on {model} ·{' '}
        {replay.speed}× speed, long waits skipped
      </span>
      {status !== 'running' && (
        <button
          type="button"
          onClick={() => {
            reset()
            window.history.replaceState(null, '', '#')
          }}
          className="text-xs font-medium underline"
        >
          Watch another
        </button>
      )}
    </div>
  )
}
