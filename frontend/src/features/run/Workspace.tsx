import { useMutation } from '@tanstack/react-query'
import { createRun } from '../../api/runs.ts'
import { UploadPanel } from '../upload/UploadPanel.tsx'
import { Viewer } from '../viewer/Viewer.tsx'
import { AgentSteps } from './AgentSteps.tsx'
import { useRunStore } from './runStore.ts'
import { useRunStream } from './useRunStream.ts'

export function Workspace() {
  const runId = useRunStore((s) => s.runId)
  const status = useRunStore((s) => s.status)
  const startRun = useRunStore((s) => s.startRun)
  useRunStream(runId)

  const create = useMutation({
    mutationFn: ({ file, width }: { file: File; width?: number }) => createRun(file, width),
    onSuccess: (res) => startRun(res.run_id),
  })

  return (
    <div className="grid gap-8 lg:grid-cols-[320px_1fr]">
      <aside className="space-y-6">
        <UploadPanel
          busy={create.isPending || status === 'running'}
          onSubmit={(file, width) => create.mutate({ file, width })}
        />
        {create.error && (
          <p role="alert" className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">
            {create.error.message}
          </p>
        )}
        <AgentSteps />
      </aside>
      <main className="min-w-0">
        <Viewer />
      </main>
    </div>
  )
}
