import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { HealthResponse } from '../../api/health.ts'
import { StatusPage } from './StatusPage.tsx'

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <StatusPage />
    </QueryClientProvider>,
  )
}

const health: HealthResponse = {
  status: 'degraded',
  version: '0.1.0',
  checks: {
    database: { status: 'unavailable', latency_ms: null, detail: 'OperationalError' },
    renderer: { status: 'ok', latency_ms: 4, detail: null },
  },
  config: {
    llm_provider: 'anthropic',
    llm_model: 'claude-haiku-5-5',
    app_mode: 'live',
    byok_enabled: false,
    server_key_configured: false,
  },
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('StatusPage', () => {
  it('shows each service status and the LLM config', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(health))))
    renderPage()

    expect(await screen.findByText('degraded')).toBeInTheDocument()
    expect(screen.getByText('ok · 4 ms')).toBeInTheDocument()
    expect(screen.getByText('unavailable (OperationalError)')).toBeInTheDocument()
    expect(screen.getByText('anthropic / claude-haiku-5-5')).toBeInTheDocument()
  })

  it('shows the backend as unavailable when the API cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    renderPage()

    expect(await screen.findByText('unavailable (not reachable)')).toBeInTheDocument()
  })
})
