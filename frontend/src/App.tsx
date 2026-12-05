import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { fetchHealth } from './api/health.ts'
import { REPO_URL, STATIC } from './static/staticApi.ts'
import { EvalsPage } from './features/evals/EvalsPage.tsx'
import { LibraryPage } from './features/library/LibraryPage.tsx'
import { Workspace } from './features/run/Workspace.tsx'
import { StatusPage } from './features/status/StatusPage.tsx'

function useHash() {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const onChange = () => setHash(window.location.hash)
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return hash
}

function StaticBadge() {
  return (
    <span className="flex items-center gap-3 text-xs text-slate-500">
      <span>Static demo · recorded runs</span>
      {REPO_URL && (
        <a href={REPO_URL} className="font-medium text-slate-700 underline">
          GitHub
        </a>
      )}
    </span>
  )
}

function HealthBadge() {
  const { data, isError } = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
    refetchInterval: 15000,
    retry: false,
  })
  const ok = data?.status === 'ok'
  const label = isError ? 'backend offline' : data ? `system ${data.status}` : 'checking…'
  return (
    <a href="#status" className="flex items-center gap-2 text-xs text-slate-500 hover:text-slate-700">
      <span
        className={`size-2 rounded-full ${isError ? 'bg-rose-500' : ok ? 'bg-emerald-500' : 'bg-amber-400'}`}
      />
      {label}
    </a>
  )
}

export default function App() {
  const hash = useHash()
  return (
    <div className="min-h-screen bg-white text-slate-900">
      <header className="border-b border-slate-200">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3">
          <nav className="flex items-center gap-6">
            <a href="#" className="font-semibold tracking-tight">
              Design-to-Code Agent
            </a>
            {!STATIC && (
              <a
                href="#library"
                className={`text-sm ${hash === '#library' ? 'font-medium text-indigo-700' : 'text-slate-500 hover:text-slate-700'}`}
              >
                Library
              </a>
            )}
            <a
              href="#evals"
              className={`text-sm ${hash.startsWith('#evals') ? 'font-medium text-indigo-700' : 'text-slate-500 hover:text-slate-700'}`}
            >
              Evals
            </a>
          </nav>
          {STATIC ? <StaticBadge /> : <HealthBadge />}
        </div>
      </header>
      <div className="mx-auto max-w-7xl px-6 py-8">
        {!STATIC && hash === '#status' ? (
          <StatusPage />
        ) : !STATIC && hash === '#library' ? (
          <LibraryPage />
        ) : hash === '#evals' || hash.startsWith('#evals/') ? (
          <EvalsPage evalId={hash.startsWith('#evals/') ? decodeURIComponent(hash.slice(7)) : null} />
        ) : (
          <Workspace />
        )}
      </div>
    </div>
  )
}
