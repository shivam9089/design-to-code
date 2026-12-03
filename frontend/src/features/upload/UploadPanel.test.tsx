import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { UploadPanel } from './UploadPanel.tsx'

beforeEach(() => {
  // jsdom has no object URLs.
  URL.createObjectURL = vi.fn(() => 'blob:preview')
  URL.revokeObjectURL = vi.fn()
})
afterEach(cleanup)

const pick = (file: File) =>
  fireEvent.change(screen.getByTestId('file-input'), { target: { files: [file] } })

describe('UploadPanel', () => {
  it('submits the chosen image and viewport width', () => {
    const onSubmit = vi.fn()
    render(<UploadPanel busy={false} onSubmit={onSubmit} />)
    const button = screen.getByRole('button', { name: 'Generate code' })
    expect(button).toBeDisabled()

    const file = new File(['png'], 'shot.png', { type: 'image/png' })
    pick(file)
    fireEvent.change(screen.getByPlaceholderText('auto'), { target: { value: '1280' } })
    fireEvent.click(button)

    expect(onSubmit).toHaveBeenCalledWith(file, { viewportWidth: 1280, designSystemId: undefined, interactive: true })
    expect(screen.getByAltText('Selected screenshot')).toHaveAttribute('src', 'blob:preview')
  })

  it('passes the chosen design system', () => {
    const onSubmit = vi.fn()
    const ds = { id: 'abc123def456', name: 'Acme', created_at: '', token_count: 40, colors: 22, components: ['PlanCard'], files: [] }
    render(<UploadPanel busy={false} onSubmit={onSubmit} designSystems={[ds]} />)
    pick(new File(['png'], 'shot.png', { type: 'image/png' }))
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'abc123def456' } })
    expect(screen.getByRole('option', { name: 'Acme · 22 colors · 1 components' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Generate code' }))
    expect(onSubmit).toHaveBeenCalledWith(expect.any(File), {
      viewportWidth: undefined,
      designSystemId: 'abc123def456',
      interactive: true,
    })
  })

  it('rejects unsupported files and out-of-range widths', () => {
    render(<UploadPanel busy={false} onSubmit={vi.fn()} />)
    pick(new File(['gif'], 'anim.gif', { type: 'image/gif' }))
    expect(screen.getByText('Use a PNG, JPEG or WebP image.')).toBeInTheDocument()

    pick(new File(['png'], 'shot.png', { type: 'image/png' }))
    fireEvent.change(screen.getByPlaceholderText('auto'), { target: { value: '100' } })
    expect(screen.getByRole('button', { name: 'Generate code' })).toBeDisabled()
  })
})
