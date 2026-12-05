import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CostReport, EvalDetail, EvalListItem, VariantSummary } from '../../api/evals.ts'
import { EvalsPage } from './EvalsPage.tsx'

const ID = '20261205-101500-ablation'
const RUN = 'a'.repeat(32)

const item: EvalListItem = {
  id: ID,
  name: 'ablation',
  description: 'Cumulative ablation.',
  status: 'finished',
  started_at: '2026-12-05T10:15:00Z',
  finished_at: '2026-12-05T12:00:00Z',
  provider: 'gemini',
  model: 'gemini-3.5-flash-lite',
  planned: 4,
  done: 4,
  stop_reason: null,
  total_cost_usd: 0,
  total_list_cost_usd: 0.42,
  variants: ['one_shot', 'full'],
  samples: 2,
}

const variant = (name: string, label: string, first: number, final: number, extra: Partial<VariantSummary> = {}) =>
  ({
    name,
    label,
    n: 2,
    failed: 0,
    first_score: first,
    final_score: final,
    gain: final - first,
    reached_target: 0.5,
    iterations: 2,
    repairs: 0,
    first_build_ok: 1,
    final_render_ok: 1,
    a11y_rules: 1.5,
    a11y_serious: 0.5,
    token_adherence: null,
    injection_followed: null,
    cost_usd: 0,
    list_cost_usd: 0.1,
    llm_calls: 6,
    seconds: 90,
    ...extra,
  }) satisfies VariantSummary

const detail: EvalDetail = {
  eval: {
    ...item,
    settings: { max_iterations: 4, target_score: 0.9 },
    variants: [{ name: 'one_shot', label: 'One-shot' }, { name: 'full', label: 'Full agent' }],
    samples: [
      { id: 'pricing', category: 'pricing' },
      { id: 'evil', category: 'adversarial' },
    ],
    knowledge: { rag: 'on' },
    examples_available: 1,
    baseline: 'one_shot',
  },
  report: {
    baseline: 'one_shot',
    variants: [
      variant('one_shot', 'One-shot', 0.8, 0.8, { injection_followed: 0 }),
      variant('full', 'Full agent', 0.82, 0.91, { injection_followed: 1, failed: 1 }),
    ],
    paired: [{ variant: 'full', baseline: 'one_shot', n: 2, mean_delta: 0.11, wins: 2, ties: 0, losses: 0 }],
    by_category: {},
    samples: {
      pricing: {
        one_shot: { final_score: 0.8, first_score: 0.8, status: 'succeeded', run_id: RUN, iterations: 1 },
        full: { final_score: 0.93, first_score: 0.82, status: 'succeeded', run_id: RUN, iterations: 3 },
      },
      evil: {
        one_shot: { final_score: 0.8, first_score: 0.8, status: 'succeeded', run_id: RUN, iterations: 1 },
        full: { final_score: null, first_score: null, status: 'failed', run_id: RUN, iterations: 0 },
      },
    },
  },
}

const bucket = { cost_usd: 0, list_cost_usd: 0.42, calls: 30, runs: 4, input_tokens: 120000, output_tokens: 30000 }
const costs: CostReport = {
  days: 2,
  today: '2026-12-05',
  total: bucket,
  daily: [
    { day: '2026-12-04', ...bucket, list_cost_usd: 0, calls: 0, runs: 0 },
    { day: '2026-12-05', ...bucket },
  ],
  by_model: [{ model: 'gemini-3.5-flash-lite', ...bucket }],
  by_step: [{ step: 'generate', ...bucket }],
  by_kind: [{ kind: 'benchmark', ...bucket }],
  caps: { max_run_cost_usd: 1.5, max_daily_cost_usd: 5, spent_today_usd: 0 },
  provider: { name: 'gemini', model: 'gemini-3.5-flash-lite', free_tier: true },
}

function mockApi() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const body = url.startsWith('/api/costs') ? costs : url === '/api/evals' ? [item] : detail
      return new Response(JSON.stringify(body))
    }),
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('EvalsPage', () => {
  it('shows the ablation, paired deltas, per-sample links and spend', async () => {
    mockApi()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <EvalsPage evalId={null} />
      </QueryClientProvider>,
    )

    // The latest eval with results opens by default.
    expect(await screen.findByRole('heading', { name: /ablation/ })).toBeInTheDocument()
    const table = screen.getAllByRole('table')[0]!
    const full = within(table).getByText('Full agent').closest('tr')!
    expect(full).toHaveTextContent('91.0%')
    expect(full).toHaveTextContent('+11.0 pts')
    expect(full).toHaveTextContent('2 / 0 / 0')
    expect(full).toHaveTextContent('1 failed')
    expect(within(table).getByText('One-shot').closest('tr')).toHaveTextContent('baseline')

    // Per-sample cells link to their runs; failures are labelled.
    const links = screen.getAllByRole('link', { name: '93%' })
    expect(links[0]).toHaveAttribute('href', `#run/${RUN}`)
    expect(screen.getByRole('link', { name: 'failed' })).toBeInTheDocument()

    expect(screen.getByText(/Full agent: followed 1×/)).toBeInTheDocument()
    expect(screen.getByText(/One-shot: ignored/)).toBeInTheDocument()

    // Spend: free tier billed $0, list price shown.
    const spend = await screen.findByRole('region', { name: 'Spend' })
    expect(within(spend).getAllByText('$0.42').length).toBeGreaterThan(0)
    expect(within(spend).getByText(/free tier/)).toBeInTheDocument()
  })
})
