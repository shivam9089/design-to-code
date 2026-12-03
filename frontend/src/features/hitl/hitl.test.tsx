import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RunEvent } from '../../api/runs.ts'
import { useRunStore } from '../run/runStore.ts'
import { ClarifyPanel } from './ClarifyPanel.tsx'
import { RegionSelector } from './RegionSelector.tsx'
import { ReviewBar } from './ReviewBar.tsx'

const RUN = 'a'.repeat(32)
let seq = 0
const ev = (type: RunEvent['type'], data: unknown) => ({ seq: ++seq, ts: '', type, data }) as RunEvent

const wrap = (ui: ReactNode) =>
  render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>)

const fetchMock = vi.fn(async (..._args: unknown[]) => new Response('{}', { status: 200 }))
const sentBody = (i = 0) => JSON.parse((fetchMock.mock.calls[i]![1] as RequestInit).body as string)

beforeEach(() => {
  seq = 0
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
  useRunStore.getState().startRun(RUN)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('run state', () => {
  it('pauses, resumes and records the review', () => {
    const { applyEvent } = useRunStore.getState()
    applyEvent(ev('awaiting_user', { kind: 'review', best_iteration: 0, score: 0.91 }))
    expect(useRunStore.getState()).toMatchObject({ status: 'awaiting_user', pending: { kind: 'review' } })
    applyEvent(ev('resumed', { kind: 'review', action: 'approve' }))
    expect(useRunStore.getState()).toMatchObject({ status: 'running', pending: null })
    applyEvent(ev('reviewed', { action: 'approve', saved: true, note: null }))
    expect(useRunStore.getState().review).toEqual({ action: 'approve', saved: true, note: null })
  })
})

describe('ClarifyPanel', () => {
  const pause = () =>
    useRunStore.getState().applyEvent(
      ev('awaiting_user', {
        kind: 'clarify',
        questions: [
          {
            question: 'Toggle or tabs?',
            options: ['Toggle switch', 'Tabs'],
            default: 'Toggle switch',
            impact: 'high',
            region: { x: 0.1, y: 0.1, width: 0.2, height: 0.1 },
          },
          {
            question: 'Is the menu open?',
            options: ['Open', 'Closed'],
            default: 'Closed',
            impact: 'high',
            region: { x: 0.5, y: 0.1, width: 0.2, height: 0.1 },
          },
        ],
      }),
    )

  it('sends the chosen answers, with an own answer for "Other"', async () => {
    pause()
    wrap(<ClarifyPanel />)
    expect(screen.getByText('Toggle or tabs?')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Tabs'))
    fireEvent.change(screen.getByLabelText('Other answer to: Is the menu open?'), {
      target: { value: 'Half open' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(fetchMock.mock.calls[0]![0]).toBe(`/api/runs/${RUN}/answer`)
    expect(sentBody()).toEqual({ answers: ['Tabs', 'Half open'] })
  })

  it('"Use the suggestions" sends no answers (defaults)', async () => {
    pause()
    wrap(<ClarifyPanel />)
    fireEvent.click(screen.getByRole('button', { name: 'Use the suggestions' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(sentBody()).toEqual({ answers: [null, null] })
  })

  it('is hidden unless the run waits for answers', () => {
    wrap(<ClarifyPanel />)
    expect(screen.queryByRole('region', { name: 'Questions about the design' })).not.toBeInTheDocument()
  })
})

describe('RegionSelector', () => {
  it('reports the dragged box as fractions of the preview', () => {
    const onChange = vi.fn()
    render(<RegionSelector region={null} onChange={onChange} />)
    const layer = screen.getByTestId('region-selector')
    layer.getBoundingClientRect = () => ({ left: 100, top: 50, width: 400, height: 200 }) as DOMRect
    fireEvent.pointerDown(layer, { clientX: 140, clientY: 70, pointerId: 1 })
    fireEvent.pointerMove(layer, { clientX: 300, clientY: 150, pointerId: 1 })
    fireEvent.pointerUp(layer, { clientX: 300, clientY: 150, pointerId: 1 })
    expect(onChange).toHaveBeenCalledWith({ x: 0.1, y: 0.1, width: 0.4, height: 0.4 })

    fireEvent.pointerDown(layer, { clientX: 140, clientY: 70, pointerId: 1 })
    fireEvent.pointerUp(layer, { clientX: 141, clientY: 70, pointerId: 1 }) // a click, not a drag
    expect(onChange).toHaveBeenLastCalledWith(null)
  })
})

describe('ReviewBar', () => {
  const pause = () =>
    useRunStore.getState().applyEvent(ev('awaiting_user', { kind: 'review', best_iteration: 1, score: 0.9 }))

  it('approves and saves', async () => {
    pause()
    wrap(<ReviewBar />)
    expect(screen.getByText(/Best version #1 · score 90%/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve and save' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(fetchMock.mock.calls[0]![0]).toBe(`/api/runs/${RUN}/approve`)
    expect(sentBody()).toEqual({ save: true })
  })

  it('refines a selected region with feedback', async () => {
    pause()
    wrap(<ReviewBar />)
    fireEvent.click(screen.getByRole('button', { name: 'Refine a region' }))
    expect(useRunStore.getState().refining).toBe(true)
    const apply = screen.getByRole('button', { name: 'Apply to this region' })
    expect(apply).toBeDisabled() // no region yet
    useRunStore.getState().setRegion({ x: 0.1, y: 0.2, width: 0.3, height: 0.1 })
    fireEvent.change(await screen.findByLabelText('Feedback for the selected region'), {
      target: { value: 'More padding' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Apply to this region' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(fetchMock.mock.calls[0]![0]).toBe(`/api/runs/${RUN}/refine`)
    expect(sentBody()).toEqual({ region: { x: 0.1, y: 0.2, width: 0.3, height: 0.1 }, feedback: 'More padding' })
    await waitFor(() => expect(useRunStore.getState().refining).toBe(false))
  })

  it('shows the outcome after the review', () => {
    useRunStore.getState().applyEvent(ev('reviewed', { action: 'approve', saved: true, note: null }))
    useRunStore.getState().applyEvent(
      ev('run_finished', { status: 'succeeded', total_cost_usd: 0, duration_ms: 1 }),
    )
    wrap(<ReviewBar />)
    expect(screen.getByRole('status').textContent).toContain('Approved and saved as an example.')
  })
})
