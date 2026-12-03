import { assetUrl, type ExampleInfo, type Retrieved, type RetrievalHit } from '../../api/runs.ts'

const RANK_LABEL: Record<string, string> = { vector: 'vec', text: 'kw', fused: 'rrf' }

function Ranks({ ranks }: { ranks: RetrievalHit['ranks'] }) {
  const entries = Object.entries(ranks)
  if (entries.length === 0) return null
  return (
    <span className="text-[10px] text-slate-400" title="Rank in vector search, keyword search and the fused list">
      {entries.map(([k, v]) => `${RANK_LABEL[k] ?? k} #${v}`).join(' · ')}
    </span>
  )
}

function Examples({ examples }: { examples: ExampleInfo[] }) {
  return (
    <section aria-label="Similar past runs">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Similar past runs</h3>
      <ul className="mt-2 grid gap-3 sm:grid-cols-2">
        {examples.map((ex) => (
          <li key={ex.run_id} className="overflow-hidden rounded-lg border border-slate-200">
            <a href={`#run/${ex.run_id}`} className="block hover:bg-slate-50">
              <img
                src={assetUrl(ex.run_id, 'reference.png')}
                alt={`Saved example: ${ex.page_type}`}
                className="h-28 w-full border-b border-slate-100 object-cover object-top"
              />
              <div className="space-y-1 p-2.5 text-xs">
                <p className="font-medium text-slate-800">{ex.page_type}</p>
                <p className="line-clamp-2 text-slate-500">{ex.summary}</p>
                <p className="text-slate-400" title="0.7 × image (CLIP) + 0.3 × analysis text">
                  similarity {ex.similarity.toFixed(2)} (image {ex.image_similarity.toFixed(2)} · text{' '}
                  {ex.text_similarity.toFixed(2)}) · score {Math.round(ex.score * 100)}%
                </p>
              </div>
            </a>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-slate-400">Their final code went into the prompt as few-shot examples.</p>
    </section>
  )
}

/** What the retrieve step found, and what it put in the generation prompt. */
export function ContextView({ retrieved }: { retrieved: Retrieved }) {
  if (retrieved.mode === null) {
    // No component knowledge base: only examples were retrieved.
    return <div className="space-y-5 text-sm">{retrieved.examples?.length ? <Examples examples={retrieved.examples} /> : null}</div>
  }
  // A hit is marked when this query is the one that put it in the prompt.
  const chosenFor = new Set(retrieved.components.flatMap((c) => c.queries.map((q) => `${q}\u0000${c.name}`)))
  const examples = retrieved.examples ?? []
  const iconsFor = new Set(retrieved.icons.flatMap((i) => i.names.map((n) => `${i.query}\u0000${n}`)))
  const queries = retrieved.queries

  return (
    <div className="space-y-5 text-sm">
      <p className="text-xs text-slate-500">
        {queries.length} queries · {retrieved.mode === 'rerank' ? 'hybrid search + rerank' : retrieved.mode} ·{' '}
        {retrieved.chars.toLocaleString()} chars of docs in the prompt · {retrieved.ms} ms
      </p>

      <section aria-label="Used in the prompt">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Used in the prompt</h3>
        {retrieved.components.length === 0 && retrieved.icons.length === 0 ? (
          <p className="mt-2 text-slate-500">Nothing relevant was found; only the component catalog was included.</p>
        ) : (
          <ul className="mt-2 flex flex-wrap gap-2">
            {retrieved.components.map((c) => (
              <li
                key={c.name}
                className="rounded-md border border-indigo-200 bg-indigo-50 px-2 py-1 text-xs"
                title={`Matched: ${c.queries.join(', ')} · rerank score ${c.score}`}
              >
                <span className="font-medium text-indigo-800">{c.name}</span>
                {c.library === 'ds' && (
                  <span className="ml-1 rounded bg-teal-50 px-1 text-[10px] text-teal-700">design system</span>
                )}
                <span className="ml-1.5 text-indigo-500">← {c.queries.join(', ')}</span>
              </li>
            ))}
            {retrieved.icons.map((i) => (
              <li key={i.query} className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs">
                <span className="text-slate-500">“{i.query}” →</span>{' '}
                <span className="font-mono text-slate-800">{i.names.join(', ')}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {examples.length > 0 && <Examples examples={examples} />}

      <section aria-label="Queries">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Queries and top hits</h3>
        <ol className="mt-2 divide-y divide-slate-100 rounded-lg border border-slate-200">
          {queries.map((q, qi) => (
            <li key={qi} className="p-2.5">
              <div className="flex items-center gap-2">
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] ${
                    q.kind === 'icon' ? 'bg-amber-50 text-amber-700' : 'bg-sky-50 text-sky-700'
                  }`}
                >
                  {q.kind}
                </span>
                <span className="font-medium">{q.query}</span>
              </div>
              <ul className="mt-1.5 space-y-0.5">
                {q.hits.map((h, i) => {
                  const key = `${q.query}\u0000${h.component}`
                  const used = q.kind === 'icon' ? iconsFor.has(key) : chosenFor.has(key)
                  return (
                    <li key={h.id} className="flex items-baseline justify-between gap-3 text-xs">
                      <span className={used ? 'text-slate-900' : 'text-slate-400'}>
                        {i + 1}. <span className="font-mono">{h.component}</span>
                        {q.kind === 'component' && <span className="text-slate-400"> · {h.section}</span>}
                        {used && <span className="ml-1 text-emerald-600">✓</span>}
                      </span>
                      <span className="flex shrink-0 items-baseline gap-2">
                        <Ranks ranks={h.ranks} />
                        <span className="tabular-nums text-slate-500">{h.score.toFixed(2)}</span>
                      </span>
                    </li>
                  )
                })}
                {q.hits.length === 0 && <li className="text-xs text-slate-400">no hits</li>}
              </ul>
            </li>
          ))}
        </ol>
      </section>

      <details className="rounded-lg border border-slate-200">
        <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-slate-600">
          Prompt context ({retrieved.chars.toLocaleString()} chars)
        </summary>
        <pre className="max-h-[50vh] overflow-auto border-t border-slate-100 bg-slate-50 p-3 text-xs whitespace-pre-wrap">
          {retrieved.context}
        </pre>
      </details>
    </div>
  )
}
