import { describe, expect, it } from 'vitest'
import type { RunEvent } from '../../api/runs.ts'
import { initialRunState, reduceRun } from './runState.ts'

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

const events: RunEvent[] = [
  { seq: 1, ts, type: 'run_started', data: { viewport: { width: 800, height: 600 }, provider: 'anthropic', model: 'claude-haiku-5-5' } },
  { seq: 2, ts, type: 'step_started', data: { step: 'analyze', label: 'Analyzing the screenshot' } },
  { seq: 3, ts, type: 'llm_call', data: call('analyze', 0.002) },
  { seq: 4, ts, type: 'analysis', data: { analysis: { page_type: 'pricing' } } },
  { seq: 5, ts, type: 'step_finished', data: { step: 'analyze', duration_ms: 1200, summary: '3 sections' } },
  { seq: 6, ts, type: 'step_started', data: { step: 'generate', label: 'Generating' } },
  { seq: 7, ts, type: 'code_delta', data: { text: 'export default ' } },
  { seq: 8, ts, type: 'code_delta', data: { text: 'function App() {}' } },
  { seq: 9, ts, type: 'llm_call', data: call('generate', 0.003) },
  { seq: 10, ts, type: 'file_updated', data: { path: 'App.tsx', content: 'export default function App() {}\n' } },
]

const apply = (list: RunEvent[], state = initialRunState('run1')) => list.reduce(reduceRun, state)

describe('reduceRun', () => {
  it('tracks steps, streamed code, files and cost', () => {
    const state = apply(events)
    expect(state.viewport).toEqual({ width: 800, height: 600 })
    expect(state.steps.analyze).toMatchObject({ status: 'done', durationMs: 1200, costUsd: 0.002 })
    expect(state.steps.generate.status).toBe('running')
    expect(state.streamingCode).toBe('export default function App() {}')
    expect(state.files['App.tsx']).toContain('export default')
    expect(state.totalCostUsd).toBeCloseTo(0.005)
    expect(state.analysis).toEqual({ page_type: 'pricing' })
  })

  it('ignores duplicate events after a reconnect', () => {
    const once = apply(events)
    const twice = apply(events.slice(5), once)
    expect(twice).toBe(once)
  })

  it('marks the failing step and the final status', () => {
    const state = apply([
      ...events.slice(0, 2),
      { seq: 3, ts, type: 'error', data: { step: 'analyze', kind: 'refusal', message: 'declined' } },
      { seq: 4, ts, type: 'run_finished', data: { status: 'failed', total_cost_usd: 0.001, duration_ms: 900 } },
    ])
    expect(state.steps.analyze.status).toBe('failed')
    expect(state.error?.message).toBe('declined')
    expect(state.status).toBe('failed')
    expect(state.totalCostUsd).toBe(0.001)
  })

  it('keeps the latest score and marks the evaluate step', () => {
    const scored: RunEvent = {
      seq: 13,
      ts,
      type: 'scored',
      data: {
        score: 0.76,
        pixel_score: 0.89,
        ssim: 0.73,
        critique_score: null,
        weights: { ssim: 0.667, pixel: 0.333 },
        regions: [{ x: 0, y: 0, width: 80, height: 80, pixel_mismatch: 0.3, ssim: 0.5, severity: 'high' }],
        size_mismatch: null,
      },
    }
    const state = apply([
      ...events,
      { seq: 11, ts, type: 'step_finished', data: { step: 'generate', duration_ms: 10, summary: '1 file' } },
      { seq: 12, ts, type: 'step_started', data: { step: 'evaluate', label: 'Comparing' } },
      scored,
      { seq: 14, ts, type: 'step_finished', data: { step: 'evaluate', duration_ms: 120, summary: 'score 76%' } },
    ])
    expect(state.score).toMatchObject({ score: 0.76, seq: 13 })
    expect(state.score?.regions).toHaveLength(1)
    expect(state.steps.evaluate.status).toBe('done')
  })
})
