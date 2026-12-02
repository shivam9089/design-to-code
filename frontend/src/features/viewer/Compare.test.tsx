import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { ScoreData } from '../../api/runs.ts'
import { DiffView, OverlayView } from './Compare.tsx'

const viewport = { width: 800, height: 600 }
const score: ScoreData & { seq: number } = {
  seq: 7,
  iteration: 2,
  issues: [
    {
      title: 'Cards too wide',
      category: 'size',
      severity: 'high',
      region: { x: 0.1, y: 0.5, width: 0.5, height: 0.25 },
      observed: '400px cards',
      expected: '320px cards',
      fix: 'w-[320px]',
    },
  ],
  score: 0.763,
  pixel_score: 0.887,
  ssim: 0.731,
  critique_score: null,
  weights: { ssim: 0.667, pixel: 0.333 },
  regions: [
    { x: 480, y: 480, width: 320, height: 120, pixel_mismatch: 0.36, ssim: 0.45, severity: 'high' },
    { x: 0, y: 80, width: 80, height: 80, pixel_mismatch: 0.05, ssim: 0.8, severity: 'low' },
  ],
  size_mismatch: null,
}

describe('DiffView', () => {
  it('shows the scores, the heatmap and one box per region', () => {
    render(<DiffView runId="r1" viewport={viewport} score={score} />)
    expect(screen.getByText('76%')).toBeInTheDocument()
    expect(screen.getByText('0.73')).toBeInTheDocument()
    expect(screen.getByAltText('Difference heatmap')).toHaveAttribute('src', '/api/runs/r1/assets/iterations/2/diff.png?v=7')
    const boxes = screen.getAllByTestId('diff-region')
    expect(boxes).toHaveLength(2)
    expect(boxes[0]).toHaveStyle({ left: '480px', top: '480px', width: '320px' })
  })

  it('lists critique issues and highlights the hovered one', () => {
    render(<DiffView runId="r1" viewport={viewport} score={score} />)
    expect(screen.getByText('Cards too wide')).toBeInTheDocument()
    expect(screen.getByText('→ w-[320px]')).toBeInTheDocument()
    expect(screen.queryByTestId('issue-region')).toBeNull()
    fireEvent.mouseEnter(screen.getByText('Cards too wide').closest('li')!)
    expect(screen.getByTestId('issue-region')).toHaveStyle({ left: '80px', top: '300px', width: '400px' })
  })

  it('says so when nothing differs', () => {
    render(<DiffView runId="r1" viewport={viewport} score={{ ...score, regions: [] }} />)
    expect(screen.getByText(/No region differs/)).toBeInTheDocument()
  })
})

describe('OverlayView', () => {
  it('swipes by default and fades on request', () => {
    render(<OverlayView runId="r1" viewport={viewport} renderAsset="iterations/1/render.png" version={3} />)
    const renderImg = screen.getByAltText('Render')
    expect(renderImg).toHaveAttribute('src', '/api/runs/r1/assets/iterations/1/render.png?v=3')
    expect(renderImg.style.clipPath).toMatch(/inset\(0(px)? 0(px)? 0(px)? 50%\)/)

    fireEvent.click(screen.getByRole('radio', { name: 'fade' }))
    fireEvent.change(screen.getByLabelText('Render opacity'), { target: { value: '30' } })
    expect(renderImg).toHaveStyle({ opacity: '0.3' })
  })
})
