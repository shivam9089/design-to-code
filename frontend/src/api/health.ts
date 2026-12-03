// Mirrors backend `HealthResponse` (backend/app/api/health.py).
// Phase 3 replaces hand-written types with types generated from the backend's OpenAPI schema.

export type DependencyCheck = {
  status: 'ok' | 'unavailable'
  latency_ms: number | null
  detail: string | null
}

export type HealthResponse = {
  status: 'ok' | 'degraded'
  version: string
  checks: Record<string, DependencyCheck>
  config: {
    llm_provider: string
    llm_model: string
    app_mode: string
    byok_enabled: boolean
    server_key_configured: boolean
    checkpointer?: string
    rag?: string
    design_systems?: string
    examples?: string
  }
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch('/api/health')
  if (!res.ok) throw new Error(`Health check failed: HTTP ${res.status}`)
  return (await res.json()) as HealthResponse
}
