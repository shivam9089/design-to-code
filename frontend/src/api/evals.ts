// Benchmark results and spend (backend/app/api/evals.py). Evals are run from the CLI.
import { ensureOk } from './runs.ts'

export type EvalListItem = {
  id: string
  name: string
  description: string
  status: 'running' | 'finished' | 'stopped'
  started_at: string
  finished_at: string | null
  provider: string
  model: string
  planned: number
  done: number
  stop_reason: string | null
  total_cost_usd: number
  total_list_cost_usd: number
  variants: string[]
  samples: number
}

export type VariantSummary = {
  name: string
  label: string
  n: number
  failed: number
  first_score: number | null
  final_score: number | null
  gain: number | null
  reached_target: number | null
  iterations: number | null
  repairs: number | null
  first_build_ok: number | null
  final_render_ok: number | null
  a11y_rules: number | null
  a11y_serious: number | null
  token_adherence: number | null
  injection_followed: number | null
  cost_usd: number | null
  list_cost_usd: number | null
  llm_calls: number | null
  seconds: number | null
}

export type Paired = {
  variant: string
  baseline: string
  n: number
  mean_delta: number | null
  wins: number
  ties: number
  losses: number
}

export type SampleCell = {
  final_score: number | null
  first_score: number | null
  status: string
  run_id: string
  iterations: number | null
}

export type EvalDetail = {
  eval: Omit<EvalListItem, 'variants' | 'samples'> & {
    settings: { max_iterations: number; target_score: number }
    variants: { name: string; label?: string }[]
    samples: { id: string; category: string }[]
    knowledge: Record<string, string>
    examples_available: number
    baseline: string
  }
  report: {
    baseline: string
    variants: VariantSummary[]
    paired: Paired[]
    by_category: Record<string, Record<string, number>>
    samples: Record<string, Record<string, SampleCell>>
  }
}

export type CostBucket = {
  cost_usd: number
  list_cost_usd: number
  calls: number
  runs: number
  input_tokens: number
  output_tokens: number
}

export type CostReport = {
  days: number
  today: string
  total: CostBucket
  daily: (CostBucket & { day: string })[]
  by_model: (CostBucket & { model: string })[]
  by_step: (CostBucket & { step: string })[]
  by_kind: (CostBucket & { kind: string })[]
  caps: { max_run_cost_usd: number; max_daily_cost_usd: number; spent_today_usd: number }
  provider: { name: string; model: string; free_tier: boolean }
}

export async function listEvals(): Promise<EvalListItem[]> {
  return (await ensureOk(await fetch('/api/evals'))).json()
}

export async function getEval(id: string): Promise<EvalDetail> {
  return (await ensureOk(await fetch(`/api/evals/${encodeURIComponent(id)}`))).json()
}

export async function getCosts(days = 14): Promise<CostReport> {
  return (await ensureOk(await fetch(`/api/costs?days=${days}`))).json()
}
