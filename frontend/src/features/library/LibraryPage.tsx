import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import {
  deleteDesignSystem,
  deleteExample,
  getDesignSystem,
  listDesignSystems,
  listExamples,
  searchKnowledge,
  uploadDesignSystem,
  type DesignSystemDetail,
} from '../../api/library.ts'
import { assetUrl, ensureOk } from '../../api/runs.ts'

const btn = 'rounded-md px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50'

async function listSamples(): Promise<string[]> {
  return (await ensureOk(await fetch('/api/design-systems/samples'))).json()
}

async function installSample(name: string): Promise<DesignSystemDetail> {
  return (await ensureOk(await fetch(`/api/design-systems/samples/${name}`, { method: 'POST' }))).json()
}

function UploadForm({ onCreated }: { onCreated: (id: string) => void }) {
  const queryClient = useQueryClient()
  const [tokens, setTokens] = useState<File | null>(null)
  const [components, setComponents] = useState<File[]>([])
  const [name, setName] = useState('')
  const samples = useQuery({ queryKey: ['design-system-samples'], queryFn: listSamples })

  const done = (ds: DesignSystemDetail) => {
    void queryClient.invalidateQueries({ queryKey: ['design-systems'] })
    onCreated(ds.id)
  }
  const upload = useMutation({
    mutationFn: () => uploadDesignSystem(tokens!, components, name || undefined),
    onSuccess: (ds) => {
      setTokens(null)
      setComponents([])
      setName('')
      done(ds)
    },
  })
  const sample = useMutation({ mutationFn: installSample, onSuccess: done })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (tokens) upload.mutate()
  }
  const error = upload.error ?? sample.error

  return (
    <form onSubmit={submit} className="space-y-3 rounded-xl border border-slate-200 p-4 text-sm">
      <h3 className="font-semibold">Add a design system</h3>
      <label className="block">
        <span className="text-slate-600">tokens.json</span>
        <input
          type="file"
          accept=".json,application/json"
          aria-label="tokens.json"
          onChange={(e) => setTokens(e.target.files?.[0] ?? null)}
          className="mt-1 block w-full text-xs"
        />
      </label>
      <label className="block">
        <span className="text-slate-600">Components (optional, .tsx)</span>
        <input
          type="file"
          accept=".tsx,.ts"
          multiple
          aria-label="Component files"
          onChange={(e) => setComponents(Array.from(e.target.files ?? []))}
          className="mt-1 block w-full text-xs"
        />
      </label>
      <label className="block">
        <span className="text-slate-600">Name (optional)</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="from tokens.json"
          className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1"
        />
      </label>
      <button type="submit" disabled={!tokens || upload.isPending} className={`${btn} bg-indigo-600 text-white`}>
        {upload.isPending ? 'Uploading…' : 'Upload'}
      </button>
      {samples.data && samples.data.length > 0 && (
        <p className="text-xs text-slate-500">
          Or install a sample:{' '}
          {samples.data.map((s) => (
            <button
              key={s}
              type="button"
              disabled={sample.isPending}
              onClick={() => sample.mutate(s)}
              className="mr-2 font-medium text-indigo-700 underline"
            >
              {s}
            </button>
          ))}
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-md bg-rose-50 p-2 text-xs text-rose-700">
          {error.message}
        </p>
      )}
      <p className="text-xs text-slate-400">
        Format: see <code>data/design-systems/README.md</code>. Colors become Tailwind classes (
        <code>bg-brand-600</code>); <code>semantic</code> restyles the shadcn/ui components; components are
        mounted as <code>./ds/&lt;Name&gt;</code>.
      </p>
    </form>
  )
}

function ColorGrid({ colors }: { colors: Record<string, string> }) {
  const families = new Map<string, [string, string][]>()
  for (const [name, value] of Object.entries(colors)) {
    const m = /^(.*)-(\d+)$/.exec(name)
    const family = m ? m[1] : name
    families.set(family, [...(families.get(family) ?? []), [name, value]])
  }
  return (
    <div className="space-y-2">
      {[...families].map(([family, items]) => (
        <div key={family} className="flex items-center gap-3">
          <span className="w-20 shrink-0 font-mono text-xs text-slate-500">{family}</span>
          <div className="flex flex-wrap gap-1">
            {items.map(([name, value]) => (
              <span
                key={name}
                title={`${name}: ${value}`}
                className="size-8 rounded border border-slate-200"
                style={{ backgroundColor: value }}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function SearchBox({ library }: { library: string }) {
  const [query, setQuery] = useState('')
  const search = useMutation({ mutationFn: (q: string) => searchKnowledge(q, library) })
  return (
    <div className="space-y-2">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (query.trim()) search.mutate(query.trim())
        }}
        className="flex gap-2"
      >
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Test search, e.g. “pricing card”"
          aria-label="Test search"
          className="flex-1 rounded-md border border-slate-300 px-2 py-1 text-sm"
        />
        <button type="submit" className={`${btn} border border-slate-300`} disabled={search.isPending}>
          Search
        </button>
      </form>
      {search.error && <p className="text-xs text-rose-600">{search.error.message}</p>}
      {search.data && (
        <ol className="space-y-1 text-xs">
          {search.data.map((h) => (
            <li key={h.id} className="flex justify-between gap-3">
              <span>
                <span className="font-mono">{h.component}</span> <span className="text-slate-400">· {h.section}</span>
              </span>
              <span className="tabular-nums text-slate-500">{h.score.toFixed(2)}</span>
            </li>
          ))}
          {search.data.length === 0 && <li className="text-slate-400">no hits</li>}
        </ol>
      )}
    </div>
  )
}

function DesignSystemDetails({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const { data, error } = useQuery({ queryKey: ['design-system', id], queryFn: () => getDesignSystem(id) })
  const remove = useMutation({
    mutationFn: () => deleteDesignSystem(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['design-systems'] })
      onDeleted()
    },
  })
  if (error) return <p className="text-sm text-rose-600">{error.message}</p>
  if (!data) return <p className="text-sm text-slate-400">Loading…</p>
  const t = data.tokens
  const groups: [string, Record<string, string>, string][] = [
    ['Fonts', t.font, 'font'],
    ['Font sizes', t.text, 'text'],
    ['Radii', t.radius, 'rounded'],
    ['Shadows', t.shadow, 'shadow'],
  ]

  return (
    <article aria-label={`Design system ${data.name}`} className="space-y-5 rounded-xl border border-slate-200 p-5 text-sm">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h3 className="text-lg font-semibold">{data.name}</h3>
          <p className="text-xs text-slate-500">
            {data.token_count} tokens · {data.components.length} components · id {data.id}
          </p>
        </div>
        {confirming ? (
          <span className="flex items-center gap-2 text-xs">
            Delete it?
            <button type="button" onClick={() => remove.mutate()} className={`${btn} bg-rose-600 text-white`}>
              Delete
            </button>
            <button type="button" onClick={() => setConfirming(false)} className={`${btn} border border-slate-300`}>
              Cancel
            </button>
          </span>
        ) : (
          <button type="button" onClick={() => setConfirming(true)} className={`${btn} border border-slate-300`}>
            Delete…
          </button>
        )}
      </header>

      <section>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Colors</h4>
        <ColorGrid colors={t.color} />
      </section>

      {Object.keys(t.semantic).length > 0 && (
        <section>
          <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            shadcn/ui theme overrides
          </h4>
          <ul className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs">
            {Object.entries(t.semantic).map(([k, v]) => (
              <li key={k} className="flex items-center gap-2">
                {k !== 'radius' && (
                  <span className="size-3 rounded-sm border border-slate-200" style={{ backgroundColor: v }} />
                )}
                <span className="font-mono">--{k}</span>
                <span className="text-slate-400">{t.semantic_refs[k] ?? v}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {groups.some(([, items]) => Object.keys(items).length > 0) && (
        <section className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
          {groups.map(([label, items, prefix]) =>
            Object.entries(items).map(([n, v]) => (
              <p key={`${label}-${n}`}>
                <span className="font-mono">
                  {prefix}-{n}
                </span>{' '}
                <span className="text-slate-400">{v}</span>
              </p>
            )),
          )}
        </section>
      )}

      {data.files.length > 0 && (
        <section>
          <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Components</h4>
          <ul className="space-y-1">
            {data.files.map((f) => (
              <li key={f}>
                <details className="rounded-md border border-slate-200">
                  <summary className="cursor-pointer px-3 py-1.5 font-mono text-xs">./ds/{f}</summary>
                  <pre className="max-h-72 overflow-auto border-t border-slate-100 bg-slate-50 p-3 text-xs">
                    {data.files_content[f]}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Search its index</h4>
        <SearchBox library={`ds:${data.id}`} />
      </section>
    </article>
  )
}

function Examples() {
  const queryClient = useQueryClient()
  const { data } = useQuery({ queryKey: ['examples'], queryFn: listExamples })
  const remove = useMutation({
    mutationFn: deleteExample,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['examples'] }),
  })
  if (!data) return null
  return (
    <section aria-label="Saved examples" className="space-y-3">
      <div>
        <h2 className="text-lg font-semibold">Saved examples</h2>
        <p className="text-sm text-slate-500">
          Finished runs saved with “Save as example”. A new run gets the code of the most similar ones
          {data.min_score !== null &&
            ` (score ≥ ${Math.round(data.min_score * 100)}%, similarity ≥ ${data.min_similarity})`}
          .
        </p>
      </div>
      {data.examples.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
          No saved examples yet.
        </p>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {data.examples.map((ex) => (
            <li key={ex.run_id} className="overflow-hidden rounded-xl border border-slate-200 text-sm">
              <a href={`#run/${ex.run_id}`}>
                <img
                  src={assetUrl(ex.run_id, 'reference.png')}
                  alt={ex.page_type}
                  className="h-36 w-full border-b border-slate-100 object-cover object-top"
                />
              </a>
              <div className="space-y-1 p-3">
                <p className="font-medium">{ex.page_type}</p>
                <p className="line-clamp-2 text-xs text-slate-500">{ex.summary}</p>
                <p className="flex items-center justify-between text-xs text-slate-400">
                  <span>
                    score {Math.round(ex.score * 100)}% · {ex.model}
                  </span>
                  <button type="button" onClick={() => remove.mutate(ex.run_id)} className="text-rose-600 hover:underline">
                    Remove
                  </button>
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Design systems and saved examples: what the agent can use besides the component docs. */
export function LibraryPage() {
  const { data: systems, error } = useQuery({ queryKey: ['design-systems'], queryFn: listDesignSystems })
  const [selected, setSelected] = useState<string | null>(null)
  const current = selected ?? systems?.[0]?.id ?? null

  return (
    <div className="space-y-12">
      <section className="space-y-4">
        <div>
          <h2 className="text-lg font-semibold">Design systems</h2>
          <p className="text-sm text-slate-500">
            Pick one when you start a run: its tokens restyle the sandbox and its components are offered to the
            agent.
          </p>
        </div>
        {error && <p className="text-sm text-rose-600">{error.message}</p>}
        <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
          <div className="space-y-4">
            <ul className="space-y-2">
              {systems?.map((ds) => (
                <li key={ds.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(ds.id)}
                    className={`w-full rounded-lg border px-3 py-2 text-left text-sm ${
                      ds.id === current ? 'border-indigo-400 bg-indigo-50' : 'border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    <span className="font-medium">{ds.name}</span>
                    <span className="block text-xs text-slate-500">
                      {ds.colors} colors · {ds.components.length} components
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <UploadForm onCreated={setSelected} />
          </div>
          {current ? (
            <DesignSystemDetails key={current} id={current} onDeleted={() => setSelected(null)} />
          ) : (
            <p className="rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">
              No design systems yet. Upload a tokens.json or install the sample.
            </p>
          )}
        </div>
      </section>
      <Examples />
    </div>
  )
}
