// Mirrors backend/app/runs/models.py (RunEvent) and backend/app/llm/base.py (LLMCall).
// Hand-written for now; could be generated from the OpenAPI schema later (Phase 10).
import { keyHeaders, useVisitorKey } from '../features/demo/visitorKey.ts'
import { STATIC, staticRunAsset } from '../static/staticApi.ts'

export type Viewport = { width: number; height: number }
export type StepId =
  | 'analyze'
  | 'clarify'
  | 'extract_tokens'
  | 'retrieve'
  | 'generate'
  | 'render'
  | 'repair'
  | 'evaluate'
  | 'patch'
  | 'finalize'
  | 'review'
export type RunStatus = 'running' | 'awaiting_user' | 'succeeded' | 'completed_with_errors' | 'failed'
export type IterationKind = 'generate' | 'patch' | 'refine'
export type Decision = 'first' | 'improved' | 'regressed' | 'broken' | 'no_change' | 'refined'

/** Fractions (0–1) of the screenshot. */
export type Region = { x: number; y: number; width: number; height: number }

export type ClarifyQuestion = {
  question: string
  options: string[]
  default: string
  impact: 'high' | 'low'
  region: Region
}

/** What a paused (interactive) run waits for. */
export type Pending =
  | { kind: 'clarify'; questions: ClarifyQuestion[] }
  | { kind: 'review'; best_iteration: number; score: number }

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

/** A problem found by the LLM visual critique. `region` is in fractions (0–1) of the image. */
export type CritiqueIssue = {
  title: string
  category: string
  severity: 'high' | 'medium' | 'low'
  region: { x: number; y: number; width: number; height: number }
  observed: string
  expected: string
  fix: string
}

export type ScoreData = {
  iteration: number
  score: number
  pixel_score: number
  ssim: number
  critique_score: number | null
  weights: Record<string, number>
  summary?: string
  issues: CritiqueIssue[]
  regions: DiffRegion[]
  size_mismatch: { original: [number, number]; render: [number, number] } | null
  /** Color utilities in the code by kind; null without a design system. */
  token_usage?: TokenUsage | null
}

export type TokenUsage = {
  token: number
  theme: number
  arbitrary: number
  palette: number
  total: number
  adherence: number | null
  off_system: string[]
}

export type ColorMapping = {
  hex: string
  usage: string
  source: 'measured' | 'estimated'
  token: string | null
  token_hex: string | null
  delta_e: number | null
  match: 'exact' | 'near' | 'none'
}

export type TokensInfo = {
  palette: { hex: string; share: number }[]
  mapping: ColorMapping[]
  design_system: { id: string; name: string } | null
  context: string
}

export type ExampleInfo = {
  run_id: string
  similarity: number
  image_similarity: number
  text_similarity: number
  score: number
  page_type: string
  summary: string
  design_system_id: string | null
}

/** One search hit (a chunk of the component docs or an icon). `ranks` are 1-based ranks per
 * retriever: vector, text, and the fused list the reranker started from. */
export type RetrievalHit = {
  id: string
  component: string
  section: string
  score: number
  ranks: Partial<Record<'vector' | 'text' | 'fused', number>>
}

export type Retrieved = {
  /** null when only examples were retrieved (no component knowledge base). */
  mode: string | null
  queries: { query: string; kind: 'component' | 'icon'; hits: RetrievalHit[] }[]
  components: { name: string; library?: 'shadcn' | 'ds'; score: number; queries: string[] }[]
  icons: { query: string; names: string[] }[]
  context: string
  chars: number
  ms: number
  examples?: ExampleInfo[]
  examples_context?: string
}

export type BuildError = { message: string; file?: string | null; line?: number | null }

export type RenderInfo = {
  iteration: number
  ok: boolean
  has_screenshot: boolean
  build_errors: BuildError[]
  console_errors: string[]
  timings: Record<string, number | null>
}

export type IterationFinished = {
  iteration: number
  decision: Decision
  score: number | null
  best_iteration: number | null
  best_score: number | null
  reverted: boolean
  next: 'patch' | 'finalize'
  stop_reason: string | null
}

type EventOf<T extends string, D> = { seq: number; ts: string; type: T; data: D }

export type RunEvent =
  | EventOf<
      'run_started',
      {
        viewport: Viewport
        provider: string
        model: string
        limits?: { max_iterations: number; target_score: number }
        design_system?: { id: string; name: string } | null
        interactive?: boolean
        byok?: boolean // ran on the visitor's own key
        replay?: ReplayInfo // a recorded run played back (no LLM calls)
      }
    >
  | EventOf<'step_started', { step: StepId; label: string; iteration?: number | null }>
  | EventOf<
      'step_finished',
      { step: StepId; iteration?: number | null; duration_ms: number; summary: string }
    >
  | EventOf<'llm_call', LLMCall>
  | EventOf<'analysis', { analysis: Record<string, unknown> }>
  | EventOf<'tokens', TokensInfo>
  | EventOf<'retrieved', { retrieved: Retrieved | null }>
  | EventOf<'iteration_started', { iteration: number; kind: IterationKind; issues?: string[] }>
  | EventOf<'code_delta', { text: string; reset?: boolean }>
  | EventOf<'file_updated', { path: string; content: string; iteration?: number }>
  | EventOf<
      'patch_applied',
      { iteration: number; applied: string[]; failed: { reason: string; why: string }[] }
    >
  | EventOf<'render_done', RenderInfo>
  | EventOf<'scored', ScoreData>
  | EventOf<'iteration_finished', IterationFinished>
  | EventOf<
      'finalized',
      {
        best_iteration: number | null
        score: number | null
        iterations: number
        stop_reason: string | null
      }
    >
  | EventOf<'awaiting_user', Pending>
  | EventOf<'resumed', { kind: 'clarify' | 'review' | 'restart'; answers?: string[]; action?: string }>
  | EventOf<'reviewed', { action: 'approve' | 'done' | 'refine'; saved?: boolean; note?: string | null; feedback?: string }>
  | EventOf<'error', { step: StepId; kind: string; message: string }>
  | EventOf<
      'run_finished',
      {
        status: RunStatus
        total_cost_usd: number
        score?: number | null
        best_iteration?: number | null
        stop_reason?: string | null
        duration_ms: number
      }
    >

export type ReplayInfo = { slug: string; title: string; speed: number; recorded_at: string }

export type CreateRunResponse = { run_id: string; viewport: Viewport }

/** Throws the API's `detail` message for a failed response. */
export async function ensureOk(res: Response): Promise<Response> {
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
    const detail = typeof body?.detail === 'string' ? body.detail : `HTTP ${res.status}`
    throw new Error(detail)
  }
  return res
}

export async function createRun(
  image: File,
  options: { viewportWidth?: number; designSystemId?: string; interactive?: boolean } = {},
): Promise<CreateRunResponse> {
  const form = new FormData()
  form.append('image', image)
  if (options.viewportWidth) form.append('viewport_width', String(options.viewportWidth))
  if (options.designSystemId) form.append('design_system_id', options.designSystemId)
  if (options.interactive) form.append('interactive', 'true')

  const visitor = useVisitorKey.getState().visitor
  if (visitor) {
    form.append('provider', visitor.provider)
    form.append('model', visitor.model)
  }
  const res = await ensureOk(await fetch('/api/runs', { method: 'POST', body: form, headers: keyHeaders() }))
  return (await res.json()) as CreateRunResponse
}

export type RunSnapshot = {
  saved_as_example: boolean
  trace_url: string | null
  run: {
    status: RunStatus
    score: number | null
    eval: { eval_id: string; sample: string; variant: string } | null
    byok: boolean
    replay_of: string | null
  }
}

export async function fetchRun(runId: string): Promise<RunSnapshot> {
  const res = await ensureOk(await fetch(`/api/runs/${runId}`))
  return (await res.json()) as RunSnapshot
}

export async function saveExample(runId: string): Promise<{ note: string | null }> {
  const res = await ensureOk(await fetch(`/api/runs/${runId}/example`, { method: 'POST' }))
  return (await res.json()) as { note: string | null }
}

/** `version` busts the browser cache when an asset is rewritten (e.g. a new render). */
export const assetUrl = (runId: string, name: string, version?: number) =>
  STATIC ? staticRunAsset(runId, name) : `/api/runs/${runId}/assets/${name}${version ? `?v=${version}` : ''}`
export const eventsUrl = (runId: string) => `/api/runs/${runId}/events`

/** Path of a per-iteration asset, e.g. iterationAsset(2, 'diff.png'). */
export const iterationAsset = (iteration: number, name: string) => `iterations/${iteration}/${name}`

export async function fetchRenderHtml(runId: string, iteration: number): Promise<string> {
  const res = await fetch(assetUrl(runId, iterationAsset(iteration, 'render.html')))
  if (!res.ok) throw new Error(`Could not load the render (HTTP ${res.status})`)
  return res.text()
}

async function post(path: string, body: unknown): Promise<void> {
  await ensureOk(
    // A paused run on a visitor's key continues only with the key sent again.
    await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...keyHeaders() },
      body: JSON.stringify(body),
    }),
  )
}

/** Answers to the clarify questions, in order; null uses the default. */
export const answerQuestions = (runId: string, answers: (string | null)[]) =>
  post(`/api/runs/${runId}/answer`, { answers })

export const refineRegion = (runId: string, region: Region, feedback: string) =>
  post(`/api/runs/${runId}/refine`, { region, feedback })

/** Ends the review: save=true approves and saves the run as an example. */
export const approveRun = (runId: string, save: boolean) => post(`/api/runs/${runId}/approve`, { save })
