import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { fetchDemoInfo } from '../../api/demo.ts'
import { listDesignSystems } from '../../api/library.ts'
import { createRun } from '../../api/runs.ts'
import { RecordingsGallery } from '../demo/RecordingsGallery.tsx'
import { ReplayBanner } from '../demo/ReplayBanner.tsx'
import { LiveAccess } from '../demo/TryLive.tsx'
import { useVisitorKey } from '../demo/visitorKey.ts'
import { type RunOptions, UploadPanel } from '../upload/UploadPanel.tsx'
import { ClarifyPanel } from '../hitl/ClarifyPanel.tsx'
import { ReviewBar } from '../hitl/ReviewBar.tsx'
import { Viewer } from '../viewer/Viewer.tsx'
import { AgentSteps } from './AgentSteps.tsx'
import { ExportCode } from './ExportCode.tsx'
import { RunLinks } from './RunLinks.tsx'
import { SaveExample } from './SaveExample.tsx'
import { useRunStore } from './runStore.ts'
import { useRunStream } from './useRunStream.ts'

const RUN_HASH = /^#run\/([a-f0-9]{32})$/

/** Opens the run named in the URL (`#run/<id>`), so a refresh or a shared link shows it again;
 * finished runs replay from their saved events. */
function useRunFromHash(runId: string | null, startRun: (id: string) => void) {
  useEffect(() => {
    const open = () => {
      const id = RUN_HASH.exec(window.location.hash)?.[1]
      if (id && id !== useRunStore.getState().runId) startRun(id)
    }
    open()
    window.addEventListener('hashchange', open)
    return () => window.removeEventListener('hashchange', open)
  }, [startRun])

  useEffect(() => {
    if (runId && window.location.hash !== `#run/${runId}`) {
      window.history.replaceState(null, '', `#run/${runId}`)
    }
  }, [runId])
}

export function Workspace() {
  const runId = useRunStore((s) => s.runId)
  const status = useRunStore((s) => s.status)
  const startRun = useRunStore((s) => s.startRun)
  useRunStream(runId)
  useRunFromHash(runId, startRun)

  const demo = useQuery({ queryKey: ['demo'], queryFn: fetchDemoInfo, staleTime: 60_000 })
  const visitor = useVisitorKey((s) => s.visitor)
  // Live runs need the server's key (live mode) or the visitor's own (BYOK).
  const canRunLive = demo.data ? demo.data.live || (demo.data.byok && visitor !== null) : true
  const designSystems = useQuery({ queryKey: ['design-systems'], queryFn: listDesignSystems, enabled: canRunLive })
  const create = useMutation({
    mutationFn: ({ file, options }: { file: File; options: RunOptions }) => createRun(file, options),
    onSuccess: (res) => startRun(res.run_id),
  })

  return (
    <div className="grid gap-8 lg:grid-cols-[320px_1fr]">
      <aside className="space-y-6">
        {demo.data && <LiveAccess info={demo.data} />}
        {canRunLive && (
          <UploadPanel
            busy={create.isPending || status === 'running'}
            onSubmit={(file, options) => create.mutate({ file, options })}
            designSystems={designSystems.data}
          />
        )}
        {create.error && (
          <p role="alert" className="rounded-md bg-rose-50 p-3 text-sm text-rose-700">
            {create.error.message}
          </p>
        )}
        <AgentSteps />
        <ExportCode />
        <SaveExample />
        <RunLinks />
      </aside>
      <main className="min-w-0 space-y-4">
        <ReplayBanner />
        <ClarifyPanel />
        <ReviewBar />
        {status === 'idle' && (demo.data?.recordings ?? 0) > 0 ? (
          <RecordingsGallery onStart={startRun} compact={canRunLive} />
        ) : (
          <Viewer />
        )}
      </main>
    </div>
  )
}
