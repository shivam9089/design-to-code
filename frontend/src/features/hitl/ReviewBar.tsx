import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { approveRun, refineRegion } from '../../api/runs.ts'
import { useRunStore } from '../run/runStore.ts'

const btn = 'rounded-lg px-3 py-1.5 text-sm font-medium transition disabled:opacity-50'

/** The run finished its loop and waits for the user: approve, finish, or refine a region. */
export function ReviewBar() {
  const runId = useRunStore((s) => s.runId)
  const pending = useRunStore((s) => s.pending)
  const review = useRunStore((s) => s.review)
  const status = useRunStore((s) => s.status)
  const refining = useRunStore((s) => s.refining)
  const region = useRunStore((s) => s.region)
  const setRefining = useRunStore((s) => s.setRefining)
  const [feedback, setFeedback] = useState('')
  const queryClient = useQueryClient()

  const approve = useMutation({
    mutationFn: (save: boolean) => approveRun(runId!, save),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['examples'] }),
  })
  const refine = useMutation({
    mutationFn: () => refineRegion(runId!, region!, feedback.trim()),
    onSuccess: () => {
      setFeedback('')
      setRefining(false)
    },
  })
  const error = approve.error ?? refine.error

  if (!runId) return null
  if (pending?.kind !== 'review') {
    // After the review: what happened.
    if (!review || status === 'running' || review.action === 'refine') return null
    return (
      <p role="status" className="mb-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
        {review.action === 'approve'
          ? review.saved
            ? `Approved and saved as an example.${review.note ? ` ${review.note}` : ''}`
            : 'Approved (examples are unavailable, so it was not saved).'
          : 'Done. This version was kept without saving it as an example.'}
      </p>
    )
  }

  const busy = approve.isPending || refine.isPending || approve.isSuccess
  return (
    <section aria-label="Review" className="mb-4 space-y-3 rounded-xl border border-violet-200 bg-violet-50/50 p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p>
          <span className="font-semibold text-violet-900">Your review.</span>{' '}
          <span className="text-violet-800/80">
            Best version #{pending.best_iteration} · score {Math.round(pending.score * 100)}%
          </span>
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => approve.mutate(true)}
            className={`${btn} bg-violet-600 text-white hover:bg-violet-500`}
          >
            Approve and save
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setRefining(!refining)}
            aria-pressed={refining}
            className={`${btn} border border-violet-300 ${refining ? 'bg-violet-100' : 'bg-white'}`}
          >
            Refine a region
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => approve.mutate(false)}
            className={`${btn} border border-slate-300 bg-white`}
          >
            Done
          </button>
        </div>
      </div>

      {refining && (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (region && feedback.trim()) refine.mutate()
          }}
        >
          <p className="text-xs text-violet-800">
            {region
              ? `Region selected (${Math.round(region.width * 100)}% × ${Math.round(region.height * 100)}% of the page). Describe the change:`
              : 'Drag a box on the preview around the part to change.'}
          </p>
          <textarea
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            maxLength={1000}
            rows={2}
            aria-label="Feedback for the selected region"
            placeholder="e.g. More padding, and match the font weight of the original"
            className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5"
          />
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={!region || !feedback.trim() || refine.isPending}
              className={`${btn} bg-violet-600 text-white hover:bg-violet-500`}
            >
              Apply to this region
            </button>
            <button type="button" onClick={() => setRefining(false)} className={`${btn} text-slate-600`}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {error && <p className="text-xs text-rose-600">{error.message}</p>}
    </section>
  )
}
