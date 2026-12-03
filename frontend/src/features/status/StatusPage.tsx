import { useQuery } from '@tanstack/react-query'
import { fetchHealth, type DependencyCheck } from '../../api/health.ts'

function Dot({ ok }: { ok: boolean }) {
  return (
    <span
      aria-hidden
      className={`inline-block size-2.5 rounded-full ${ok ? 'bg-emerald-500' : 'bg-rose-500'}`}
    />
  )
}

function ServiceRow({ name, check }: { name: string; check: DependencyCheck }) {
  const ok = check.status === 'ok'
  return (
    <li className="flex items-center justify-between py-3">
      <span className="flex items-center gap-3 font-medium capitalize">
        <Dot ok={ok} />
        {name}
      </span>
      <span className="text-sm text-slate-500">
        {ok ? `ok · ${check.latency_ms} ms` : `unavailable${check.detail ? ` (${check.detail})` : ''}`}
      </span>
    </li>
  )
}

export function StatusPage() {
  const { data, error, isPending } = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
    refetchInterval: 5000,
    retry: false,
  })

  return (
    <main className="mx-auto max-w-2xl px-6 py-16 text-slate-900">
      <h1 className="text-3xl font-semibold tracking-tight">Design-to-Code Agent</h1>
      <p className="mt-2 text-slate-500">
        Screenshot → React + Tailwind, with a self-correcting AI agent.
      </p>

      <section className="mt-10 rounded-xl border border-slate-200 p-6">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">System status</h2>
          {data && (
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                data.status === 'ok'
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'bg-amber-50 text-amber-700'
              }`}
            >
              {data.status}
            </span>
          )}
        </div>

        {isPending && <p className="mt-4 text-sm text-slate-500">Checking services…</p>}

        {error && (
          <ul className="mt-2 divide-y divide-slate-100">
            <ServiceRow
              name="backend"
              check={{ status: 'unavailable', latency_ms: null, detail: 'not reachable' }}
            />
          </ul>
        )}

        {data && (
          <>
            <ul className="mt-2 divide-y divide-slate-100">
              <ServiceRow
                name="backend"
                check={{ status: 'ok', latency_ms: null, detail: null }}
              />
              {Object.entries(data.checks).map(([name, check]) => (
                <ServiceRow key={name} name={name} check={check} />
              ))}
            </ul>

            <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-2 border-t border-slate-100 pt-4 text-sm">
              <dt className="text-slate-500">LLM</dt>
              <dd>
                {data.config.llm_provider} / {data.config.llm_model}
              </dd>
              <dt className="text-slate-500">Mode</dt>
              <dd>{data.config.app_mode}</dd>
              <dt className="text-slate-500">Server API key</dt>
              <dd>{data.config.server_key_configured ? 'configured' : 'not set'}</dd>
              <dt className="text-slate-500">Bring your own key</dt>
              <dd>{data.config.byok_enabled ? 'enabled' : 'disabled'}</dd>
              {(['checkpointer', 'rag', 'design_systems', 'examples'] as const).map((key) =>
                data.config[key] ? (
                  <div key={key} className="contents">
                    <dt className="text-slate-500">{key === 'rag' ? 'Component docs (RAG)' : key.replace('_', ' ')}</dt>
                    <dd>{data.config[key]}</dd>
                  </div>
                ) : null,
              )}
              <dt className="text-slate-500">Version</dt>
              <dd>{data.version}</dd>
            </dl>
          </>
        )}
      </section>
    </main>
  )
}
