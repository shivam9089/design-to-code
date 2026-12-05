import { describe, expect, it } from 'vitest'
import type { RunEvent, ScoreData } from '../../api/runs.ts'
import { defaultIteration, initialRunState, reduceRun } from './runState.ts'

const ts = '2026-12-02T00:00:00Z'
const call = (step: string, cost: number) => ({
  step,
  provider: 'anthropic',
  model: 'claude-haiku-5-5',
  usage: { input_tokens: 100, output_tokens: 50, cache_read_input_tokens: 80, cache_creation_input_tokens: 0 },
  cost_usd: cost,
  latency_ms: 10,
  stop_reason: 'end_turn',
})
const scoreData = (iteration: number, score: number): ScoreData => ({
  iteration,
  score,
  pixel_score: 0.9,
  ssim: 0.8,
  critique_score: 0.75,
  weights: { ssim: 0.4, pixel: 0.2, critique: 0.4 },
  summary: 'close',
  issues: [],
  regions: [],
  size_mismatch: null,
})
const render = (iteration: number) => ({
  iteration,
  ok: true,
  has_screenshot: true,
  build_errors: [],
  console_errors: [],
  timings: {},
})

let seq = 0
const ev = (type: RunEvent['type'], data: unknown) => ({ seq: ++seq, ts, type, data }) as RunEvent

function loopEvents(): RunEvent[] {
  seq = 0
  return [
    ev('run_started', {
      viewport: { width: 800, height: 600 },
      provider: 'anthropic',
      model: 'claude-haiku-5-5',
      limits: { max_iterations: 4, target_score: 0.9 },
    }),
    ev('step_started', { step: 'analyze', label: 'Analyzing', iteration: null }),
    ev('llm_call', call('analyze', 0.002)),
    ev('analysis', { analysis: { page_type: 'pricing' } }),
    ev('step_finished', { step: 'analyze', iteration: null, duration_ms: 1200, summary: '3 sections' }),
    // Iteration 0: generate → render → evaluate
    ev('iteration_started', { iteration: 0, kind: 'generate' }),
    ev('step_started', { step: 'generate', label: 'Generating', iteration: 0 }),
    ev('code_delta', { text: 'export default ' }),
    ev('code_delta', { text: 'function App() {}' }),
    ev('llm_call', call('generate', 0.003)),
    ev('file_updated', { path: 'App.tsx', content: 'v0', iteration: 0 }),
    ev('step_finished', { step: 'generate', iteration: 0, duration_ms: 900, summary: '1 line' }),
    ev('step_started', { step: 'render', label: 'Rendering', iteration: 0 }),
    ev('render_done', render(0)),
    ev('step_finished', { step: 'render', iteration: 0, duration_ms: 300, summary: 'rendered' }),
    ev('step_started', { step: 'evaluate', label: 'Comparing', iteration: 0 }),
    ev('llm_call', call('critique', 0.001)),
    ev('scored', scoreData(0, 0.7)),
    ev('step_finished', { step: 'evaluate', iteration: 0, duration_ms: 400, summary: 'score 70%' }),
    ev('iteration_finished', {
      iteration: 0, decision: 'first', score: 0.7, best_iteration: 0, best_score: 0.7,
      reverted: false, next: 'patch', stop_reason: null,
    }),
    // Iteration 1: patch → render → evaluate, worse → reverted
    ev('iteration_started', { iteration: 1, kind: 'patch', issues: ['Cards too wide'] }),
    ev('step_started', { step: 'patch', label: 'Fixing 1 issue', iteration: 1 }),
    ev('llm_call', call('patch', 0.004)),
    ev('patch_applied', { iteration: 1, applied: ['Cards too wide'], failed: [] }),
    ev('file_updated', { path: 'App.tsx', content: 'v1', iteration: 1 }),
    ev('step_finished', { step: 'patch', iteration: 1, duration_ms: 500, summary: '1 of 1' }),
    ev('step_started', { step: 'render', label: 'Rendering', iteration: 1 }),
    ev('render_done', render(1)),
    ev('scored', scoreData(1, 0.6)),
    ev('iteration_finished', {
      iteration: 1, decision: 'regressed', score: 0.6, best_iteration: 0, best_score: 0.7,
      reverted: true, next: 'finalize', stop_reason: 'Used all 2 iterations.',
    }),
    ev('file_updated', { path: 'App.tsx', content: 'v0', iteration: 0 }), // the revert
  ]
}

const apply = (list: RunEvent[], state = initialRunState('run1')) => list.reduce(reduceRun, state)

describe('reduceRun', () => {
  it('builds one timeline entry per iteration', () => {
    const state = apply(loopEvents())
    expect(state.limits).toEqual({ max_iterations: 4, target_score: 0.9 })
    expect(state.steps.analyze).toMatchObject({ status: 'done', costUsd: 0.002 })
    expect(state.iterations).toHaveLength(2)

    const [first, second] = state.iterations
    expect(first.steps.map((s) => s.id)).toEqual(['generate', 'render', 'evaluate'])
    expect(first.steps.find((s) => s.id === 'evaluate')?.costUsd).toBe(0.001) // critique call
    expect(first).toMatchObject({ decision: 'first', status: 'done', files: { 'App.tsx': 'v0' } })
    expect(first.score?.score).toBe(0.7)

    expect(second).toMatchObject({ kind: 'patch', targets: ['Cards too wide'], decision: 'regressed', reverted: true })
    expect(second.files).toEqual({ 'App.tsx': 'v1' }) // the revert doesn't rewrite iteration 1
    expect(second.patch?.applied).toEqual(['Cards too wide'])

    expect(state.files['App.tsx']).toBe('v0') // working files went back to the best version
    expect(state.bestIteration).toBe(0)
    expect(state.stopReason).toBe('Used all 2 iterations.')
    expect(state.streamingCode).toBe('export default function App() {}')
    expect(state.totalCostUsd).toBeCloseTo(0.01)
  })

  it('ignores duplicate events after a reconnect', () => {
    const events = loopEvents()
    const once = apply(events)
    expect(apply(events.slice(5), once)).toBe(once)
  })

  it('marks the failing step and the final status', () => {
    const events = loopEvents().slice(0, 2)
    const state = apply([
      ...events,
      { seq: 3, ts, type: 'error', data: { step: 'analyze', kind: 'refusal', message: 'declined' } },
      { seq: 4, ts, type: 'run_finished', data: { status: 'failed', total_cost_usd: 0.001, duration_ms: 900 } },
    ])
    expect(state.steps.analyze.status).toBe('failed')
    expect(state.error?.message).toBe('declined')
    expect(state.status).toBe('failed')
  })

  it('shows the latest rendered iteration while running and the best one when done', () => {
    const running = apply(loopEvents())
    expect(defaultIteration(running)).toBe(1)
    const done = reduceRun(running, {
      seq: 999, ts, type: 'run_finished',
      data: { status: 'succeeded', total_cost_usd: 0.01, duration_ms: 5000, best_iteration: 0, score: 0.7 },
    })
    expect(defaultIteration(done)).toBe(0)
  })

  it('records the retrieve step and its result, or that RAG was off', () => {
    seq = 0
    const retrieved = {
      mode: 'rerank',
      queries: [{ query: 'billing toggle', kind: 'component' as const, hits: [] }],
      components: [{ name: 'switch', score: 4.9, queries: ['billing toggle'] }],
      icons: [{ query: 'check mark', names: ['Check'] }],
      context: '## UI library',
      chars: 13,
      ms: 40,
    }
    const before = apply([loopEvents()[0]!])
    expect(before.retrieved).toBeUndefined()
    const state = apply([
      loopEvents()[0]!,
      ev('step_started', { step: 'retrieve', label: 'Retrieving', iteration: null }),
      ev('retrieved', { retrieved }),
      ev('step_finished', { step: 'retrieve', iteration: null, duration_ms: 40, summary: '1 component(s)' }),
    ])
    expect(state.steps.retrieve).toMatchObject({ status: 'done', summary: '1 component(s)' })
    expect(state.retrieved?.components[0]?.name).toBe('switch')
    expect(state.iterations).toEqual([]) // a top-level step, not part of an iteration

    const off = apply([loopEvents()[0]!, ev('retrieved', { retrieved: null })])
    expect(off.retrieved).toBeNull()
  })

  it('records the measured colors and the design system', () => {
    const tokens = {
      palette: [{ hex: '#ffffff', share: 1 }],
      mapping: [],
      design_system: { id: 'abc123def456', name: 'Acme' },
      context: '',
    }
    const started = loopEvents()[0]!
    const state = apply([
      { ...started, data: { ...started.data, design_system: { id: 'abc123def456', name: 'Acme' } } } as RunEvent,
      ev('step_started', { step: 'extract_tokens', label: 'Mapping colors', iteration: null }),
      ev('tokens', tokens),
      ev('step_finished', { step: 'extract_tokens', iteration: null, duration_ms: 9, summary: '3 of 4' }),
    ])
    expect(state.designSystem?.name).toBe('Acme')
    expect(state.tokens).toEqual(tokens)
    expect(state.steps.extract_tokens).toMatchObject({ status: 'done', label: 'Mapping colors' })
    expect(state.iterations).toEqual([])
  })
})

describe('code_delta reset', () => {
  it('drops the partial code when generation starts over', () => {
    let s = initialRunState()
    s = reduceRun(s, ev('code_delta', { text: 'export default fun' }))
    s = reduceRun(s, ev('code_delta', { text: '', reset: true }))
    s = reduceRun(s, ev('code_delta', { text: 'export default function App() {}' }))
    expect(s.streamingCode).toBe('export default function App() {}')
  })
})
