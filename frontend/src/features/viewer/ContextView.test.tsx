import { cleanup, render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Retrieved } from '../../api/runs.ts'
import { ContextView } from './ContextView.tsx'

const retrieved: Retrieved = {
  mode: 'rerank',
  queries: [
    {
      query: 'billing toggle',
      kind: 'component',
      hits: [
        { id: 'shadcn/switch#usage', component: 'switch', section: 'usage', score: 4.9, ranks: { vector: 1, text: 3, fused: 1 } },
        { id: 'shadcn/tabs#usage', component: 'tabs', section: 'usage', score: -6.2, ranks: { vector: 2 } },
      ],
    },
    {
      query: 'check mark',
      kind: 'icon',
      hits: [{ id: 'lucide/check', component: 'Check', section: 'icon', score: 3.4, ranks: { text: 1 } }],
    },
  ],
  components: [{ name: 'switch', score: 4.9, queries: ['billing toggle'] }],
  icons: [{ query: 'check mark', names: ['Check'] }],
  context: '## UI library in the sandbox\nimport { Switch } from "@/components/ui/switch"',
  chars: 1234,
  ms: 310,
}

describe('ContextView', () => {
  it('shows what went into the prompt and every query with its hits', () => {
    render(<ContextView retrieved={retrieved} />)

    expect(screen.getByText(/2 queries · hybrid search \+ rerank · 1,234 chars/)).toBeInTheDocument()
    const used = screen.getByRole('region', { name: 'Used in the prompt' })
    expect(within(used).getByText('switch')).toBeInTheDocument()
    expect(within(used).getByText('Check')).toBeInTheDocument()

    const queries = screen.getByRole('region', { name: 'Queries' })
    expect(within(queries).getByText('billing toggle')).toBeInTheDocument()
    // The chosen hit is marked; the rejected one is not.
    const hitRow = (name: string) => within(queries).getByText(name).closest('li')!
    expect(hitRow('switch').textContent).toContain('✓')
    expect(hitRow('tabs').textContent).not.toContain('✓')

    expect(within(queries).getByText('vec #1 · kw #3 · rrf #1')).toBeInTheDocument()

    expect(screen.getByText(/import \{ Switch \}/)).toBeInTheDocument()

    // A component chosen by one query is not marked under another query that also returned it.
    const other: Retrieved = {
      ...retrieved,
      queries: [
        ...retrieved.queries,
        { query: 'logo', kind: 'component', hits: [{ ...retrieved.queries[0]!.hits[0]!, id: 'x' }] },
      ],
    }
    cleanup()
    render(<ContextView retrieved={other} />)
    const rows = screen.getAllByText('switch').map((el) => el.closest('li')!.textContent ?? '')
    expect(rows).toHaveLength(3) // the chip, the billing-toggle hit and the logo hit
    expect(rows.filter((t) => t.includes('✓'))).toHaveLength(1) // only the billing-toggle hit
  })

  it('marks design-system components and lists similar past runs', () => {
    cleanup()
    render(
      <ContextView
        retrieved={{
          ...retrieved,
          components: [{ name: 'PlanCard', library: 'ds', score: 3.1, queries: ['plan card'] }],
          examples: [
            {
              run_id: 'e'.repeat(32),
              similarity: 0.91,
              image_similarity: 0.93,
              text_similarity: 0.86,
              score: 0.9,
              page_type: 'pricing page',
              summary: 'Three plans',
              design_system_id: null,
            },
          ],
        }}
      />,
    )
    expect(screen.getByText('design system')).toBeInTheDocument()
    const examples = screen.getByRole('region', { name: 'Similar past runs' })
    expect(within(examples).getByRole('link')).toHaveAttribute('href', `#run/${'e'.repeat(32)}`)
    expect(within(examples).getByText(/similarity 0.91 \(image 0.93 · text 0.86\) · score 90%/)).toBeInTheDocument()
  })

  it('shows only examples when there is no component knowledge base', () => {
    cleanup()
    render(
      <ContextView
        retrieved={{
          ...retrieved,
          mode: null,
          queries: [],
          components: [],
          icons: [],
          examples: [{ run_id: 'f'.repeat(32), similarity: 0.85, image_similarity: 0.9, text_similarity: 0.7, score: 0.88, page_type: 'dashboard', summary: '', design_system_id: null }],
        }}
      />,
    )
    expect(screen.getByRole('region', { name: 'Similar past runs' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Queries' })).not.toBeInTheDocument()
  })
})
