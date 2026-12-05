import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchRun, saveExample } from '../../api/runs.ts'
import { useRunStore } from './runStore.ts'

/** Saves a finished run as a few-shot example for visually similar screenshots. */
export function SaveExample() {
  const runId = useRunStore((s) => s.runId)
  const status = useRunStore((s) => s.status)
  const bestScore = useRunStore((s) => s.bestScore)
  const replay = useRunStore((s) => s.replay)
  const byok = useRunStore((s) => s.byok)
  const queryClient = useQueryClient()
  const finished = runId !== null && status !== 'running' && status !== 'idle' && status !== 'awaiting_user' && bestScore !== null

  const snapshot = useQuery({
    queryKey: ['run', runId],
    queryFn: () => fetchRun(runId!),
    enabled: finished,
  })
  const save = useMutation({
    mutationFn: () => saveExample(runId!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['run', runId] })
      void queryClient.invalidateQueries({ queryKey: ['examples'] })
    },
  })
  // Replays aren't runs of this server, and visitors' designs never become examples.
  if (!finished || replay || byok) return null

  const saved = snapshot.data?.saved_as_example
  return (
    <div className="rounded-xl border border-slate-200 p-4 text-sm">
      {saved ? (
        <p className="text-emerald-700">
          ✓ Saved as an example. Similar screenshots will get this code as a reference.{' '}
          <a href="#library" className="text-xs text-slate-500 underline">
            Manage
          </a>
        </p>
      ) : (
        <>
          <button
            type="button"
            disabled={save.isPending || snapshot.isLoading}
            onClick={() => save.mutate()}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 font-medium hover:bg-slate-50 disabled:opacity-50"
          >
            {save.isPending ? 'Saving…' : 'Save as example'}
          </button>
          <p className="mt-2 text-xs text-slate-400">
            Reuses this run's final code as a few-shot example when a similar screenshot comes in.
          </p>
        </>
      )}
      {save.data?.note && <p className="mt-2 text-xs text-amber-700">{save.data.note}</p>}
      {save.error && <p className="mt-2 text-xs text-rose-600">{save.error.message}</p>}
    </div>
  )
}
