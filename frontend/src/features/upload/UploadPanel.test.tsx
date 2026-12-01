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

    expect(onSubmit).toHaveBeenCalledWith(file, 1280)
    expect(screen.getByAltText('Selected screenshot')).toHaveAttribute('src', 'blob:preview')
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
