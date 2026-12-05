import { STATIC } from '../../static/staticApi.ts'
import { useRunStore } from './runStore.ts'

/** Download the best version as a runnable Vite + React + Tailwind project. */
export function ExportCode() {
  const runId = useRunStore((s) => s.runId)
  const status = useRunStore((s) => s.status)
  const bestScore = useRunStore((s) => s.bestScore)
  const finished = runId !== null && bestScore !== null && (status === 'succeeded' || status === 'completed_with_errors')
  if (!finished || STATIC) return null // the static demo has no server to build the project
  return (
    <div className="rounded-xl border border-slate-200 p-4 text-sm">
      <a
        href={`/api/runs/${runId}/export`}
        download
        className="block w-full rounded-lg bg-slate-900 px-3 py-2 text-center font-medium text-white hover:bg-slate-700"
      >
        Download code (.zip)
      </a>
      <p className="mt-2 text-xs text-slate-500">
        A Vite + React + Tailwind project with the components it uses. Unzip, then{' '}
        <code>npm install && npm run dev</code>.
      </p>
    </div>
  )
}
