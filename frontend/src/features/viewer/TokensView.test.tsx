import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { TokensInfo } from '../../api/runs.ts'
import { TokensView } from './TokensView.tsx'

afterEach(cleanup)

const tokens: TokensInfo = {
  palette: [
    { hex: '#ffffff', share: 0.7 },
    { hex: '#0d9488', share: 0.3 },
  ],
  mapping: [
    { hex: '#0d9488', usage: 'primary button', source: 'measured', token: 'brand-600', token_hex: '#0d9488', delta_e: 0.0, match: 'exact' },
    { hex: '#7c3aed', usage: 'badge', source: 'estimated', token: 'brand-500', token_hex: '#14b8a6', delta_e: 41.2, match: 'none' },
  ],
  design_system: { id: 'abc123def456', name: 'Acme' },
  context: '',
}

describe('TokensView', () => {
  it('shows each color with the token it maps to, and the code’s token use', () => {
    render(
      <TokensView
        tokens={tokens}
        usage={{ token: 6, theme: 2, arbitrary: 1, palette: 1, total: 10, adherence: 0.8, off_system: ['[#7c3aed]', 'white'] }}
      />,
    )
    expect(screen.getByText('Design system · Acme')).toBeInTheDocument()
    const rows = screen.getAllByRole('row').slice(1)
    expect(within(rows[0]).getByText('brand-600')).toBeInTheDocument()
    expect(within(rows[0]).getByText('match')).toBeInTheDocument()
    expect(within(rows[1]).getByText('no token')).toBeInTheDocument()
    expect(within(rows[1]).getByText(/badge \(estimated\)/)).toBeInTheDocument()
    expect(screen.getByTestId('token-adherence').textContent).toContain('80% of 10 color classes')
    expect(screen.getByTestId('token-adherence').textContent).toContain('off-system: [#7c3aed], white')
  })

  it('without a design system shows only the measured palette', () => {
    render(<TokensView tokens={{ ...tokens, design_system: null }} />)
    expect(screen.getByText('Measured colors')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Measured palette').children).toHaveLength(2)
  })
})
