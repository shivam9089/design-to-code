// Design systems, saved examples and test search (backend/app/api/design_systems.py, examples.py).
import { ensureOk } from './runs.ts'

export type DesignSystemSummary = {
  id: string
  name: string
  created_at: string
  token_count: number
  colors: number
  components: string[]
  files: string[]
}

export type DesignTokens = {
  name: string
  color: Record<string, string>
  font: Record<string, string>
  radius: Record<string, string>
  text: Record<string, string>
  shadow: Record<string, string>
  semantic: Record<string, string>
  semantic_refs: Record<string, string>
}

export type DesignSystemDetail = DesignSystemSummary & {
  tokens: DesignTokens
  theme_css: string
  files_content: Record<string, string>
}

export type SavedExample = {
  run_id: string
  page_type: string
  summary: string
  score: number
  design_system_id: string | null
  provider: string
  model: string
  created_at: string
}

export type SearchHit = {
  id: string
  component: string
  section: string
  title: string
  score: number
  ranks: Record<string, number>
  preview: string
}

export async function listDesignSystems(): Promise<DesignSystemSummary[]> {
  return (await ensureOk(await fetch('/api/design-systems'))).json()
}

export async function getDesignSystem(id: string): Promise<DesignSystemDetail> {
  return (await ensureOk(await fetch(`/api/design-systems/${id}`))).json()
}

export async function uploadDesignSystem(
  tokens: File,
  components: File[],
  name?: string,
): Promise<DesignSystemDetail> {
  const form = new FormData()
  form.append('tokens', tokens)
  for (const file of components) form.append('components', file)
  if (name) form.append('name', name)
  return (await ensureOk(await fetch('/api/design-systems', { method: 'POST', body: form }))).json()
}

export async function deleteDesignSystem(id: string): Promise<void> {
  await ensureOk(await fetch(`/api/design-systems/${id}`, { method: 'DELETE' }))
}

export async function listExamples(): Promise<{
  examples: SavedExample[]
  min_score: number | null
  min_similarity: number | null
}> {
  return (await ensureOk(await fetch('/api/examples'))).json()
}

export async function deleteExample(runId: string): Promise<void> {
  await ensureOk(await fetch(`/api/examples/${runId}`, { method: 'DELETE' }))
}

export async function searchKnowledge(query: string, library: string): Promise<SearchHit[]> {
  const res = await fetch('/api/kb/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, library, mode: 'rerank', k: 5 }),
  })
  return (await ensureOk(res)).json()
}
