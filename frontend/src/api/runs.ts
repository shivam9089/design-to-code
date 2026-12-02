// Mirrors backend/app/runs/models.py (RunEvent) and backend/app/llm/base.py (LLMCall).
// Phase 3 replaces these hand-written types with ones generated from the OpenAPI schema.

export type Viewport = { width: number; height: number }
export type StepId = 'analyze' | 'generate' | 'render' | 'evaluate'
export type RunStatus = 'running' | 'succeeded' | 'completed_with_errors' | 'failed'

export type LLMCall = {
  step: string
  provider: string
  model: string
  usage: {
    input_tokens: number
    output_tokens: number
    cache_read_input_tokens: number
    cache_creation_input_tokens: number
  }
  cost_usd: number | null
  latency_ms: number
  stop_reason: string | null
}

export type DiffRegion = {
  x: number
  y: number
  width: number
  height: number
  pixel_mismatch: number
  ssim: number
  severity: 'high' | 'medium' | 'low'
}

export type ScoreData = {
  score: number
  pixel_score: number
  ssim: number
  critique_score: number | null
  weights: Record<string, number>
  regions: DiffRegion[]
  size_mismatch: { original: [number, number]; render: [number, number] } | null
}

export type BuildError = { message: string; file?: string | null; line?: number | null }

type EventOf<T extends string, D> = { seq: number; ts: string; type: T; data: D }

export type RunEvent =
  | EventOf<'run_started', { viewport: Viewport; provider: string; model: string }>
  | EventOf<'step_started', { step: StepId; label: string }>
  | EventOf<'step_finished', { step: StepId; duration_ms: number; summary: string }>
  | EventOf<'llm_call', LLMCall>
  | EventOf<'analysis', { analysis: Record<string, unknown> }>
  | EventOf<'code_delta', { text: string }>
  | EventOf<'file_updated', { path: string; content: string }>
  | EventOf<
      'render_done',
      {
        ok: boolean
        has_screenshot: boolean
        build_errors: BuildError[]
        console_errors: string[]
        timings: Record<string, number | null>
      }
    >
  | EventOf<'scored', ScoreData>
  | EventOf<'error', { step: StepId; kind: string; message: string }>
  | EventOf<
      'run_finished',
      { status: RunStatus; total_cost_usd: number; score?: number | null; duration_ms: number }
    >

export type CreateRunResponse = { run_id: string; viewport: Viewport }

export async function createRun(image: File, viewportWidth?: number): Promise<CreateRunResponse> {
  const form = new FormData()
  form.append('image', image)
  if (viewportWidth) form.append('viewport_width', String(viewportWidth))

  const res = await fetch('/api/runs', { method: 'POST', body: form })
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
    const detail = typeof body?.detail === 'string' ? body.detail : `HTTP ${res.status}`
    throw new Error(detail)
  }
  return (await res.json()) as CreateRunResponse
}

/** `version` busts the browser cache when an asset is rewritten (e.g. a new render). */
export const assetUrl = (runId: string, name: string, version?: number) =>
  `/api/runs/${runId}/assets/${name}${version ? `?v=${version}` : ''}`
export const eventsUrl = (runId: string) => `/api/runs/${runId}/events`

export async function fetchRenderHtml(runId: string): Promise<string> {
  const res = await fetch(assetUrl(runId, 'render.html'))
  if (!res.ok) throw new Error(`Could not load the render (HTTP ${res.status})`)
  return res.text()
}
