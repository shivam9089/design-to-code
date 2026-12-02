import type {
  BuildError,
  LLMCall,
  RunEvent,
  RunStatus,
  ScoreData,
  StepId,
  Viewport,
} from '../../api/runs.ts'

export type StepStatus = 'pending' | 'running' | 'done' | 'failed'

export type StepState = {
  id: StepId
  label: string
  status: StepStatus
  durationMs: number | null
  summary: string | null
  costUsd: number
}

export type RunState = {
  runId: string | null
  status: 'idle' | RunStatus
  viewport: Viewport | null
  model: string | null
  steps: Record<StepId, StepState>
  streamingCode: string
  files: Record<string, string>
  analysis: Record<string, unknown> | null
  render: {
    ok: boolean
    hasScreenshot: boolean
    buildErrors: BuildError[]
    consoleErrors: string[]
    seq: number
  } | null
  score: (ScoreData & { seq: number }) | null
  error: { step: StepId; kind: string; message: string } | null
  calls: LLMCall[]
  totalCostUsd: number
  durationMs: number | null
  lastSeq: number
}

const STEP_LABELS: Record<StepId, string> = {
  analyze: 'Analyze the screenshot',
  generate: 'Generate React + Tailwind',
  render: 'Render in the sandbox',
  evaluate: 'Compare with the original',
}

const initialSteps = (): Record<StepId, StepState> =>
  Object.fromEntries(
    (Object.keys(STEP_LABELS) as StepId[]).map((id) => [
      id,
      { id, label: STEP_LABELS[id], status: 'pending', durationMs: null, summary: null, costUsd: 0 },
    ]),
  ) as Record<StepId, StepState>

export const initialRunState = (runId: string | null = null): RunState => ({
  runId,
  status: runId ? 'running' : 'idle',
  viewport: null,
  model: null,
  steps: initialSteps(),
  streamingCode: '',
  files: {},
  analysis: null,
  render: null,
  score: null,
  error: null,
  calls: [],
  totalCostUsd: 0,
  durationMs: null,
  lastSeq: 0,
})

const updateStep = (state: RunState, id: StepId, patch: Partial<StepState>): RunState => ({
  ...state,
  steps: { ...state.steps, [id]: { ...state.steps[id], ...patch } },
})

/** Pure reducer: applies one server event. Duplicate or old events (by seq) are ignored. */
export function reduceRun(state: RunState, event: RunEvent): RunState {
  if (event.seq <= state.lastSeq) return state
  const s = { ...state, lastSeq: event.seq }

  switch (event.type) {
    case 'run_started':
      return { ...s, status: 'running', viewport: event.data.viewport, model: event.data.model }
    case 'step_started':
      return updateStep(s, event.data.step, { status: 'running', label: event.data.label })
    case 'step_finished':
      return updateStep(s, event.data.step, {
        status: 'done',
        durationMs: event.data.duration_ms,
        summary: event.data.summary,
      })
    case 'llm_call': {
      const call = event.data
      const step = call.step as StepId
      const withCall = { ...s, calls: [...s.calls, call], totalCostUsd: s.totalCostUsd + (call.cost_usd ?? 0) }
      return step in s.steps
        ? updateStep(withCall, step, { costUsd: s.steps[step].costUsd + (call.cost_usd ?? 0) })
        : withCall
    }
    case 'analysis':
      return { ...s, analysis: event.data.analysis }
    case 'code_delta':
      return { ...s, streamingCode: s.streamingCode + event.data.text }
    case 'file_updated':
      return { ...s, files: { ...s.files, [event.data.path]: event.data.content } }
    case 'render_done':
      return {
        ...s,
        render: {
          ok: event.data.ok,
          hasScreenshot: event.data.has_screenshot,
          buildErrors: event.data.build_errors,
          consoleErrors: event.data.console_errors,
          seq: event.seq,
        },
      }
    case 'scored':
      return { ...s, score: { ...event.data, seq: event.seq } }
    case 'error':
      return updateStep({ ...s, error: event.data }, event.data.step, { status: 'failed' })
    case 'run_finished':
      return {
        ...s,
        status: event.data.status,
        totalCostUsd: event.data.total_cost_usd,
        durationMs: event.data.duration_ms,
      }
  }
}
