import { useEffect } from 'react'
import { eventsUrl, type RunEvent } from '../../api/runs.ts'
import { useRunStore } from './runStore.ts'

/**
 * Subscribes to a run's server-sent events and feeds them into the run store.
 * EventSource reconnects on its own and sends Last-Event-ID, so the server only resends
 * missed events; the reducer ignores duplicates by seq.
 */
export function useRunStream(runId: string | null) {
  const applyEvent = useRunStore((s) => s.applyEvent)

  useEffect(() => {
    if (!runId) return
    const source = new EventSource(eventsUrl(runId))
    source.onmessage = (message) => {
      const event = JSON.parse(message.data as string) as RunEvent
      applyEvent(event)
      // The server closes the stream after run_finished; stop EventSource from reconnecting.
      if (event.type === 'run_finished') source.close()
    }
    return () => source.close()
  }, [runId, applyEvent])
}
