import { recordingFile, STATIC } from '../static/staticApi.ts'
import { ensureOk, type Viewport } from './runs.ts'

export type DemoInfo = {
  app_mode: 'live' | 'replay'
  live: boolean // runs on the server's own key
  byok: boolean // visitors may run with their own key
  byok_models: Record<string, string[]> // provider → models, first is the default
  provider: string | null
  model: string | null
  recordings: number
  max_run_cost_usd: number
  max_iterations: number
}

export type Recording = {
  slug: string
  title: string
  description: string
  category: string
  provider: string
  model: string
  viewport: Viewport
  recorded_at: string
  first_score: number | null
  score: number | null
  iterations: number
  duration_ms: number
  list_cost_usd: number
  events: number
}

export async function fetchDemoInfo(): Promise<DemoInfo> {
  return (await (await ensureOk(await fetch('/api/demo'))).json()) as DemoInfo
}

export async function listRecordings(): Promise<Recording[]> {
  return (await (await ensureOk(await fetch('/api/recordings'))).json()) as Recording[]
}

export const recordingAssetUrl = (slug: string, name: string) =>
  STATIC ? recordingFile(slug, name) : `/api/recordings/${slug}/assets/${name}`

export async function replayRecording(slug: string, speed?: number): Promise<{ run_id: string }> {
  const res = await ensureOk(
    await fetch(`/api/recordings/${slug}/replay`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(speed ? { speed } : {}),
    }),
  )
  return (await res.json()) as { run_id: string }
}
