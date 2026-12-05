/**
 * Static demo (GitHub Pages): no backend. When built with VITE_STATIC=true, this module answers
 * the app's /api calls from files shipped with the site and replays recordings in the browser
 * with their recorded timing, so every page and component works unchanged.
 *
 *   recordings/<slug>/{recording.json, events.jsonl, reference.png, iterations/…}  (data/recordings)
 *   static-data/evals.json, static-data/evals/<id>.json                            (app.demo.static_site)
 *   static-data/recordings.json                                                     (built by vite.config)
 *
 * A replay's run id encodes its recording's slug (hex, 32 chars), so reloading #run/<id> works.
 */
import type { DemoInfo, Recording } from '../api/demo.ts'
import type { RunEvent } from '../api/runs.ts'

export const STATIC = import.meta.env.VITE_STATIC === 'true'
export const REPO_URL: string | undefined = import.meta.env.VITE_REPO_URL || undefined

const BASE = import.meta.env.BASE_URL // "./" on Pages
const SPEED = 2
const MAX_GAP_MS = 1500

/** "pricing" → "70726963696e67" + "0" padding (slugs ≤ 16 chars). */
export function slugToRunId(slug: string): string {
  const hex = [...new TextEncoder().encode(slug)].map((b) => b.toString(16).padStart(2, '0')).join('')
  return hex.padEnd(32, '0').slice(0, 32)
}

type StaticRecording = Recording & { source_run_id?: string }

let recordingsCache: Promise<StaticRecording[]> | null = null
/** Recording list (site files pass through the patched fetch: they aren't under /api/). */
function recordings(): Promise<StaticRecording[]> {
  recordingsCache ??= window
    .fetch(`${BASE}static-data/recordings.json`)
    .then((r) => (r.ok ? (r.json() as Promise<StaticRecording[]>) : []))
    .then((list) => {
      for (const r of list) if (r.source_run_id) sourceSlugs.set(r.source_run_id, r.slug)
      return list
    })
  return recordingsCache
}

/** The recording a run id stands for: an encoded slug, or the run a recording was made from. */
export async function slugForRun(runId: string): Promise<string | null> {
  const list = await recordings()
  const bySource = list.find((r) => r.source_run_id === runId)
  if (bySource) return bySource.slug
  const bytes = runId.match(/../g)!.map((h) => parseInt(h, 16)).filter((b) => b !== 0)
  const slug = new TextDecoder().decode(new Uint8Array(bytes))
  return list.some((r) => r.slug === slug) ? slug : null
}

function slugFromIdSync(runId: string): string {
  const bytes = runId.match(/../g)?.map((h) => parseInt(h, 16)).filter((b) => b !== 0) ?? []
  return new TextDecoder().decode(new Uint8Array(bytes))
}

/** Static URL of a recording file. */
export const recordingFile = (slug: string, name: string) => `${BASE}recordings/${slug}/${name}`

/** assetUrl() for a static replay run. Recordings made from a benchmark run use that run's id. */
export function staticRunAsset(runId: string, name: string): string {
  return recordingFile(sourceSlugs.get(runId) ?? slugFromIdSync(runId), name)
}
const sourceSlugs = new Map<string, string>() // source run id → slug, filled once recordings load

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const notHere = () => json({ detail: 'Not available in the static demo.' }, 404)

const finished = new Set<string>() // replays that have played to the end in this tab

async function handle(path: string, method: string): Promise<Response> {
  const list = await recordings()
  if (path === '/api/demo') {
    const info: DemoInfo = {
      app_mode: 'replay',
      live: false,
      byok: false,
      byok_models: {},
      provider: null,
      model: null,
      recordings: list.length,
      max_run_cost_usd: 0,
      max_iterations: 4,
    }
    return json(info)
  }
  if (path === '/api/recordings') return json(list)
  if (path === '/api/evals') return window.fetch(`${BASE}static-data/evals.json`)
  let m = /^\/api\/evals\/([\w.-]+)$/.exec(path)
  if (m) return window.fetch(`${BASE}static-data/evals/${m[1]}.json`)

  m = /^\/api\/recordings\/([a-z0-9-]+)\/replay$/.exec(path)
  if (m && method === 'POST') {
    const rec = list.find((r) => r.slug === m![1])
    if (!rec) return notHere()
    const runId = slugToRunId(rec.slug)
    finished.delete(runId)
    return json({ run_id: runId, viewport: rec.viewport }, 201)
  }

  m = /^\/api\/runs\/([a-f0-9]{32})$/.exec(path)
  if (m) {
    const slug = await slugForRun(m[1]!)
    if (!slug) return notHere()
    return json({
      run: { status: finished.has(m[1]!) ? 'succeeded' : 'running', score: null, eval: null, byok: false, replay_of: slug },
      analysis: null,
      files: null,
      assets: [],
      events: 0,
      saved_as_example: false,
      trace_url: null,
    })
  }
  return notHere()
}

/** EventSource for /api/runs/<id>/events: plays the recording's events.jsonl. */
class ReplayEventSource {
  onmessage: ((e: MessageEvent) => void) | null = null
  onerror: ((e: Event) => void) | null = null
  readyState = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private closed = false

  constructor(url: string) {
    const runId = /\/api\/runs\/([a-f0-9]{32})\/events/.exec(url)?.[1] ?? ''
    void this.start(runId)
  }

  private async start(runId: string) {
    const slug = await slugForRun(runId)
    const rec = slug ? (await recordings()).find((r) => r.slug === slug) : undefined
    if (!slug || !rec) {
      this.emitAll([
        { seq: 1, type: 'error', ts: '', data: { step: 'replay', kind: 'replay', message: 'This run is not part of the static demo. Pick a recording on the home page.' } },
        { seq: 2, type: 'run_finished', ts: '', data: { status: 'failed', total_cost_usd: 0, duration_ms: 0 } },
      ] as unknown as RunEvent[])
      return
    }
    const text = await (await window.fetch(recordingFile(slug, 'events.jsonl'))).text()
    const events = text.split('\n').filter(Boolean).map((l) => JSON.parse(l) as RunEvent)
    const first = events[0]
    if (first?.type === 'run_started') {
      ;(first.data as Record<string, unknown>).replay = { slug, title: rec.title, speed: SPEED, recorded_at: rec.recorded_at }
    }
    this.readyState = 1
    let i = 0
    const next = () => {
      if (this.closed || i >= events.length) return
      const event = events[i++]!
      if (event.type === 'run_finished') finished.add(runId)
      this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(event) }))
      const upcoming = events[i]
      if (!upcoming) return
      // The recorded gap / speed, capped so slow provider waits don't stall the replay.
      const gap = (Date.parse(upcoming.ts) - Date.parse(event.ts)) / SPEED
      this.timer = setTimeout(next, Number.isFinite(gap) ? Math.min(Math.max(gap, 0), MAX_GAP_MS) : 0)
    }
    next()
  }

  private emitAll(events: RunEvent[]) {
    for (const e of events) this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(e) }))
  }

  close() {
    this.closed = true
    this.readyState = 2
    if (this.timer) clearTimeout(this.timer)
  }
}

/** Routes /api requests to the static handlers; everything else goes to the network. */
export function installStaticApi() {
  const networkFetch = window.fetch.bind(window)
  void recordings()
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const path = url.startsWith('/api/') ? url.split('?')[0]! : null
    if (path) return handle(path, (init?.method ?? 'GET').toUpperCase())
    return networkFetch(input, init)
  }
  window.EventSource = ReplayEventSource as unknown as typeof EventSource
}
