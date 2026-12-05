import type {
  Decision,
  IterationKind,
  LLMCall,
  RenderInfo,
  Retrieved,
  RunEvent,
  Pending,
  ReplayInfo,
  RunStatus,
  ScoreData,
  StepId,
  TokensInfo,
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

export type IterationState = {
  index: number
  kind: IterationKind
  status: 'running' | 'done' | 'failed'
  targets: string[] // issue titles a patch iteration tries to fix
  steps: StepState[] // in arrival order (repair may appear more than once)
  files: Record<string, string> | null
  render: (RenderInfo & { seq: number }) | null
  score: (ScoreData & { seq: number }) | null
  patch: { applied: string[]; failed: { reason: string; why: string }[] } | null
  decision: Decision | null
  reverted: boolean
}

export type RunState = {
  runId: string | null
  status: 'idle' | RunStatus
  viewport: Viewport | null
  model: string | null
  limits: { max_iterations: number; target_score: number } | null
  steps: Record<TopLevelStep, StepState> // steps outside the iterations
  iterations: IterationState[]
  streamingCode: string // the first generation, while it streams
  files: Record<string, string> // current working files
  analysis: Record<string, unknown> | null
  retrieved: Retrieved | null | undefined // undefined: not retrieved yet; null: RAG was off
  tokens: TokensInfo | null // measured colors and design-system token mapping
  interactive: boolean
  replay: ReplayInfo | null // a recorded run played back
  byok: boolean // ran on the visitor's own key
  pending: Pending | null // what a paused run waits for
  review: { action: string; saved?: boolean; note?: string | null } | null // last review outcome
  designSystem: { id: string; name: string } | null
  bestIteration: number | null
  bestScore: number | null
  stopReason: string | null
  error: { step: StepId; kind: string; message: string } | null
  calls: LLMCall[]
  totalCostUsd: number
  durationMs: number | null
  lastSeq: number
}

const step = (id: StepId, label: string, status: StepStatus = 'pending'): StepState => ({
  id,
  label,
  status,
  durationMs: null,
  summary: null,
  costUsd: 0,
})

export const initialRunState = (runId: string | null = null): RunState => ({
  runId,
  status: runId ? 'running' : 'idle',
  viewport: null,
  model: null,
  limits: null,
  steps: {
    analyze: step('analyze', 'Analyze the screenshot'),
    clarify: step('clarify', 'Your answers'),
    extract_tokens: step('extract_tokens', 'Measure colors'),
    retrieve: step('retrieve', 'Retrieve component docs'),
    finalize: step('finalize', 'Keep the best version'),
    review: step('review', 'Save as an example'),
  },
  iterations: [],
  streamingCode: '',
  files: {},
  analysis: null,
  retrieved: undefined,
  tokens: null,
  designSystem: null,
  interactive: false,
  replay: null,
  byok: false,
  pending: null,
  review: null,
  bestIteration: null,
  bestScore: null,
  stopReason: null,
  error: null,
  calls: [],
  totalCostUsd: 0,
  durationMs: null,
  lastSeq: 0,
})

const newIteration = (index: number, kind: IterationKind, targets: string[] = []): IterationState => ({
  index,
  kind,
  status: 'running',
  targets,
  steps: [],
  files: null,
  render: null,
  score: null,
  patch: null,
  decision: null,
  reverted: false,
})

type TopLevelStep = 'analyze' | 'clarify' | 'extract_tokens' | 'retrieve' | 'finalize' | 'review'
const TOP_LEVEL: StepId[] = ['analyze', 'clarify', 'extract_tokens', 'retrieve', 'finalize', 'review']
const isTopLevel = (id: StepId): id is TopLevelStep => TOP_LEVEL.includes(id)

/** LLM call steps that are reported under another step name. */
const CALL_STEP: Record<string, StepId> = { critique: 'evaluate' }

function updateIteration(
  state: RunState,
  index: number | null | undefined,
  update: (it: IterationState) => IterationState,
): RunState {
  const i = index ?? state.iterations.length - 1
  const target = state.iterations[i]
  if (!target) return state
  const iterations = state.iterations.slice()
  iterations[i] = update(target)
  return { ...state, iterations }
}

/** Updates the latest step with this id in an iteration (the running one, if any). */
function updateIterationStep(it: IterationState, id: StepId, patch: Partial<StepState>): IterationState {
  const idx = it.steps.findLastIndex((s) => s.id === id)
  if (idx < 0) return it
  const steps = it.steps.slice()
  steps[idx] = { ...steps[idx], ...patch }
  return { ...it, steps }
}

function updateStep(
  state: RunState,
  id: StepId,
  iteration: number | null | undefined,
  patch: (s: StepState) => Partial<StepState>,
): RunState {
  if (isTopLevel(id)) {
    return { ...state, steps: { ...state.steps, [id]: { ...state.steps[id], ...patch(state.steps[id]) } } }
  }
  return updateIteration(state, iteration, (it) => {
    const current = it.steps.findLast((s) => s.id === id)
    return current ? updateIterationStep(it, id, patch(current)) : it
  })
}

/** Pure reducer: applies one server event. Duplicate or old events (by seq) are ignored. */
export function reduceRun(state: RunState, event: RunEvent): RunState {
  if (event.seq <= state.lastSeq) return state
  const s = { ...state, lastSeq: event.seq }

  switch (event.type) {
    case 'run_started':
      return {
        ...s,
        status: 'running',
        viewport: event.data.viewport,
        model: event.data.model,
        limits: event.data.limits ?? null,
        designSystem: event.data.design_system ?? null,
        interactive: event.data.interactive ?? false,
        replay: event.data.replay ?? null,
        byok: event.data.byok ?? false,
      }
    case 'step_started': {
      const { step: id, label, iteration } = event.data
      if (isTopLevel(id)) return updateStep(s, id, null, () => ({ status: 'running', label }))
      return updateIteration(s, iteration, (it) => ({ ...it, steps: [...it.steps, step(id, label, 'running')] }))
    }
    case 'step_finished':
      return updateStep(s, event.data.step, event.data.iteration, () => ({
        status: 'done',
        durationMs: event.data.duration_ms,
        summary: event.data.summary,
      }))
    case 'llm_call': {
      const call = event.data
      const id = (CALL_STEP[call.step] ?? call.step) as StepId
      const cost = call.cost_usd ?? 0
      const withCall = { ...s, calls: [...s.calls, call], totalCostUsd: s.totalCostUsd + cost }
      return updateStep(withCall, id, null, (st) => ({ costUsd: st.costUsd + cost }))
    }
    case 'analysis':
      return { ...s, analysis: event.data.analysis }
    case 'awaiting_user':
      return { ...s, status: 'awaiting_user', pending: event.data }
    case 'resumed':
      // A refinement starts a new iteration; the previous "finished" state no longer applies.
      return { ...s, status: 'running', pending: null }
    case 'reviewed':
      return { ...s, review: event.data }
    case 'tokens':
      return { ...s, tokens: event.data }
    case 'retrieved':
      return { ...s, retrieved: event.data.retrieved }
    case 'iteration_started': {
      const it = newIteration(event.data.iteration, event.data.kind, event.data.issues)
      const iterations = s.iterations.slice()
      iterations[event.data.iteration] = it
      return { ...s, iterations }
    }
    case 'code_delta':
      // reset: the provider failed mid-stream and generation starts over.
      return { ...s, streamingCode: (event.data.reset ? '' : s.streamingCode) + event.data.text }
    case 'file_updated': {
      const files = { ...s.files, [event.data.path]: event.data.content }
      const { iteration } = event.data
      // A revert re-sends an older iteration's files: that changes the working files only.
      if (iteration === undefined || iteration !== s.iterations.length - 1) return { ...s, files }
      return updateIteration({ ...s, files }, iteration, (it) => ({
        ...it,
        files: { ...(it.files ?? {}), [event.data.path]: event.data.content },
      }))
    }
    case 'patch_applied':
      return updateIteration(s, event.data.iteration, (it) => ({
        ...it,
        patch: { applied: event.data.applied, failed: event.data.failed },
      }))
    case 'render_done':
      return updateIteration(s, event.data.iteration, (it) => ({
        ...it,
        render: { ...event.data, seq: event.seq },
      }))
    case 'scored':
      return updateIteration(s, event.data.iteration, (it) => ({
        ...it,
        score: { ...event.data, seq: event.seq },
      }))
    case 'iteration_finished': {
      const d = event.data
      return updateIteration(
        { ...s, bestIteration: d.best_iteration, bestScore: d.best_score, stopReason: d.stop_reason },
        d.iteration,
        (it) => ({
          ...it,
          status: d.decision === 'broken' ? 'failed' : 'done',
          decision: d.decision,
          reverted: d.reverted,
        }),
      )
    }
    case 'finalized':
      return {
        ...s,
        bestIteration: event.data.best_iteration,
        bestScore: event.data.score,
        stopReason: event.data.stop_reason,
      }
    case 'error': {
      const withError = { ...s, error: event.data }
      const failed = updateStep(withError, event.data.step, null, () => ({ status: 'failed' }))
      return isTopLevel(event.data.step)
        ? failed
        : updateIteration(failed, null, (it) => ({ ...it, status: 'failed' }))
    }
    case 'run_finished':
      return {
        ...s,
        status: event.data.status,
        totalCostUsd: event.data.total_cost_usd,
        durationMs: event.data.duration_ms,
        bestIteration: event.data.best_iteration ?? s.bestIteration,
        bestScore: event.data.score ?? s.bestScore,
        stopReason: event.data.stop_reason ?? s.stopReason,
      }
  }
}

/** Iteration the viewer should show by default: the latest one with a render while running,
 *  the best one once the run is over. */
export function defaultIteration(state: RunState): number | null {
  if (state.status !== 'running' && state.bestIteration !== null) return state.bestIteration
  for (let i = state.iterations.length - 1; i >= 0; i--) {
    if (state.iterations[i]?.render?.has_screenshot) return i
  }
  return state.iterations.length ? state.iterations.length - 1 : null
}
