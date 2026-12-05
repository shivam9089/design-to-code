import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RunEvent } from '../api/runs.ts'
import { installStaticApi, slugForRun, slugToRunId } from './staticApi.ts'

const recordings = [
  { slug: 'pricing', title: 'Pricing page', viewport: { width: 1280, height: 800 }, recorded_at: '2026-12-04T20:00:00Z', source_run_id: 'c'.repeat(32) },
]
const events: RunEvent[] = [
  { seq: 1, ts: '2026-12-04T20:00:00Z', type: 'run_started', data: { viewport: { width: 1280, height: 800 }, provider: 'g', model: 'm' } },
  { seq: 2, ts: '2026-12-04T20:00:00.010Z', type: 'run_finished', data: { status: 'succeeded', total_cost_usd: 0, duration_ms: 1 } },
] as RunEvent[]

function stubSiteFiles() {
  const site = vi.fn(async (url: string) => {
    if (url.endsWith('static-data/recordings.json')) return new Response(JSON.stringify(recordings))
    if (url.endsWith('recordings/pricing/events.jsonl')) return new Response(events.map((e) => JSON.stringify(e)).join('\n'))
    if (url.endsWith('static-data/evals.json')) return new Response('[]')
    return new Response('missing', { status: 404 })
  })
  vi.stubGlobal('fetch', site)
  vi.stubGlobal('EventSource', class {})
  installStaticApi()
  return site
}

afterEach(() => vi.unstubAllGlobals())

describe('static demo backend', () => {
  it('encodes recording slugs as run ids and maps source runs', async () => {
    stubSiteFiles()
    expect(slugToRunId('pricing')).toMatch(/^[a-f0-9]{32}$/)
    expect(await slugForRun(slugToRunId('pricing'))).toBe('pricing')
    expect(await slugForRun('c'.repeat(32))).toBe('pricing')
    expect(await slugForRun('d'.repeat(32))).toBeNull()
  })

  it('answers /api calls from site files and refuses the rest', async () => {
    stubSiteFiles()
    const demo = await (await fetch('/api/demo')).json()
    expect(demo).toMatchObject({ app_mode: 'replay', live: false, byok: false, recordings: 1 })
    expect(await (await fetch('/api/recordings')).json()).toHaveLength(1)
    const replay = await fetch('/api/recordings/pricing/replay', { method: 'POST' })
    expect(replay.status).toBe(201)
    expect((await replay.json()).run_id).toBe(slugToRunId('pricing'))
    expect((await fetch('/api/runs', { method: 'POST' })).status).toBe(404)
  })

  it('replays the events with the replay banner data', async () => {
    stubSiteFiles()
    const got: RunEvent[] = []
    const source = new EventSource(`/api/runs/${slugToRunId('pricing')}/events`)
    source.onmessage = (m) => got.push(JSON.parse(m.data as string) as RunEvent)
    await vi.waitFor(() => expect(got.map((e) => e.type)).toEqual(['run_started', 'run_finished']))
    expect((got[0]!.data as { replay?: { slug: string } }).replay?.slug).toBe('pricing')
    source.close()
  })
})
