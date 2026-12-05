import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DemoInfo, Recording } from '../../api/demo.ts'
import { approveRun, createRun, type RunEvent } from '../../api/runs.ts'
import { useRunStore } from '../run/runStore.ts'
import { Workspace } from '../run/Workspace.tsx'
import { ReplayBanner } from './ReplayBanner.tsx'
import { useVisitorKey } from './visitorKey.ts'

const RUN = 'b'.repeat(32)
const KEY = 'sk-ant-api03-visitor-secret-1234'

const info = (over: Partial<DemoInfo> = {}): DemoInfo => ({
  app_mode: 'replay',
  live: false,
  byok: true,
  byok_models: { anthropic: ['claude-opus-5-5', 'claude-haiku-5-5'], gemini: ['gemini-3.8-flash'] },
  provider: null,
  model: null,
  recordings: 1,
  max_run_cost_usd: 1.5,
  max_iterations: 4,
  ...over,
})

const recording: Recording = {
  slug: 'pricing',
  title: 'Pricing page',
  description: 'Three tiers.',
  category: 'pricing',
  provider: 'gemini',
  model: 'gemini-3.5-flash-lite',
  viewport: { width: 1280, height: 800 },
  recorded_at: '2026-12-04T20:00:00Z',
  first_score: 0.849,
  score: 0.857,
  iterations: 3,
  duration_ms: 160000,
  list_cost_usd: 0.04,
  events: 91,
}

function mockApi(demo: DemoInfo) {
  const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
    const body =
      url === '/api/demo'
        ? demo
        : url === '/api/recordings'
          ? [recording]
          : url.endsWith('/replay')
            ? { run_id: RUN }
            : url === '/api/runs'
              ? { run_id: RUN, viewport: { width: 800, height: 600 } }
              : []
    return new Response(JSON.stringify(body), { status: url.endsWith('/replay') || url === '/api/runs' ? 201 : 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal(
    'EventSource',
    class {
      close() {}
    },
  )
  return fetchMock
}

const wrap = (ui: ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {ui}
    </QueryClientProvider>,
  )

beforeEach(() => {
  window.history.replaceState(null, '', '#') // a previous test's #run/<id> would reopen that run
  sessionStorage.clear()
  useVisitorKey.getState().clear()
  useRunStore.getState().reset()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('replay mode', () => {
  it('shows recordings instead of the upload, and starts a replay', async () => {
    const fetchMock = mockApi(info())
    wrap(<Workspace />)

    const card = await screen.findByRole('button', { name: /Pricing page/ })
    expect(card).toHaveTextContent('85% → 86%')
    expect(screen.queryByRole('button', { name: 'Generate code' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try live with your key' })).toBeInTheDocument()

    fireEvent.click(card)
    await waitFor(() => expect(useRunStore.getState().runId).toBe(RUN))
    expect(fetchMock).toHaveBeenCalledWith('/api/recordings/pricing/replay', expect.objectContaining({ method: 'POST' }))
  })

  it('labels a replay and a run on the visitor key', () => {
    useRunStore.getState().startRun(RUN)
    const started = (data: object) =>
      ({ seq: 1, ts: '', type: 'run_started', data: { viewport: { width: 1, height: 1 }, provider: 'g', model: 'm', ...data } }) as RunEvent
    useRunStore.getState().applyEvent(
      started({ replay: { slug: 'pricing', title: 'Pricing page', speed: 2, recorded_at: '2026-12-04T20:00:00Z' } }),
    )
    const { unmount } = render(<ReplayBanner />)
    expect(screen.getByText(/Replay:/).parentElement).toHaveTextContent('Pricing page')
    expect(screen.getByText(/2× speed/)).toBeInTheDocument()
    unmount()

    useRunStore.getState().startRun(RUN)
    useRunStore.getState().applyEvent(started({ byok: true }))
    render(<ReplayBanner />)
    expect(screen.getByText(/your own key/)).toBeInTheDocument()
  })
})

describe('bring your own key', () => {
  it('collects the key, shows it masked, and enables live runs', async () => {
    mockApi(info())
    wrap(<Workspace />)

    fireEvent.click(await screen.findByRole('button', { name: 'Try live with your key' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.click(within(dialog).getByLabelText('Google (Gemini)'))
    expect(within(dialog).getByRole('combobox')).toHaveValue('gemini-3.8-flash')
    fireEvent.click(within(dialog).getByLabelText('Anthropic (Claude)'))
    fireEvent.change(within(dialog).getByRole('combobox'), { target: { value: 'claude-haiku-5-5' } })
    fireEvent.change(within(dialog).getByLabelText('API key'), { target: { value: ` ${KEY} ` } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Use this key' }))

    expect(useVisitorKey.getState().visitor).toEqual({ provider: 'anthropic', model: 'claude-haiku-5-5', key: KEY })
    expect(sessionStorage.length).toBe(0) // not remembered unless asked
    expect(await screen.findByRole('button', { name: 'Generate code' })).toBeInTheDocument()
    expect(screen.getByText('sk-ant-…1234')).toBeInTheDocument()
    expect(document.body.textContent).not.toContain(KEY)

    fireEvent.click(screen.getByRole('button', { name: 'Forget key' }))
    expect(useVisitorKey.getState().visitor).toBeNull()
  })

  it('sends the key only as a header, with provider and model in the form', async () => {
    const fetchMock = mockApi(info())
    useVisitorKey.getState().set({ provider: 'anthropic', model: 'claude-haiku-5-5', key: KEY }, true)
    expect(JSON.parse(sessionStorage.getItem('d2c.visitor-key')!).key).toBe(KEY)

    await createRun(new File(['x'], 's.png', { type: 'image/png' }))
    const [url, init] = fetchMock.mock.calls.at(-1)!
    expect(url).toBe('/api/runs')
    expect((init!.headers as Record<string, string>)['X-Provider-Key']).toBe(KEY)
    const form = init!.body as FormData
    expect(form.get('provider')).toBe('anthropic')
    expect(form.get('model')).toBe('claude-haiku-5-5')
    expect([...form.values()].some((v) => v === KEY)).toBe(false)

    await approveRun(RUN, true)
    expect((fetchMock.mock.calls.at(-1)![1]!.headers as Record<string, string>)['X-Provider-Key']).toBe(KEY)
  })

  it('keeps the upload when the server runs live on its own key', async () => {
    mockApi(info({ app_mode: 'live', live: true, byok: false, recordings: 0 }))
    wrap(<Workspace />)
    expect(await screen.findByRole('button', { name: 'Generate code' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Try live with your key' })).not.toBeInTheDocument()
  })
})

describe('export', () => {
  it('offers the zip once a run has finished', async () => {
    const { ExportCode } = await import('../run/ExportCode.tsx')
    useRunStore.getState().startRun(RUN)
    const { container } = render(<ExportCode />)
    expect(container).toBeEmptyDOMElement()
    useRunStore.setState({ status: 'succeeded', bestScore: 0.9 })
    cleanup()
    render(<ExportCode />)
    expect(screen.getByRole('link', { name: 'Download code (.zip)' })).toHaveAttribute('href', `/api/runs/${RUN}/export`)
  })
})
