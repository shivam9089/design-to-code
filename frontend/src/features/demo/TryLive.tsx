import { useEffect, useState } from 'react'
import type { DemoInfo } from '../../api/demo.ts'
import { REPO_URL, STATIC } from '../../static/staticApi.ts'
import { maskKey, useVisitorKey } from './visitorKey.ts'

const PROVIDER_LABELS: Record<string, string> = {
  anthropic: 'Anthropic (Claude)',
  openai: 'OpenAI (GPT)',
  gemini: 'Google (Gemini)',
}
const KEY_HINTS: Record<string, string> = { anthropic: 'sk-ant-…', openai: 'sk-…', gemini: 'AIza…' }

/** Sidebar card: who pays for live runs here, and the visitor's key when one is set. */
export function LiveAccess({ info }: { info: DemoInfo }) {
  const visitor = useVisitorKey((s) => s.visitor)
  const clear = useVisitorKey((s) => s.clear)
  const [open, setOpen] = useState(false)

  if (!info.byok && info.live) return null
  if (STATIC) {
    return (
      <div className="rounded-xl border border-slate-200 p-4 text-sm text-slate-700">
        <p>
          A static demo: recorded runs of the agent, replayed in your browser. Nothing here calls a model.
        </p>
        <p className="mt-2 text-slate-600">
          To convert your own screenshots, run it locally with your API key
          {REPO_URL ? (
            <>
              {' '}
              (
              <a href={REPO_URL} className="text-indigo-700 underline">
                source and setup
              </a>
              )
            </>
          ) : null}
          .
        </p>
      </div>
    )
  }
  return (
    <div className="rounded-xl border border-slate-200 p-4 text-sm">
      {visitor ? (
        <>
          <p className="text-slate-700">
            Live runs use <span className="font-medium">your {PROVIDER_LABELS[visitor.provider] ?? visitor.provider}</span>{' '}
            key <code className="text-xs text-slate-500">{maskKey(visitor.key)}</code> with{' '}
            <span className="font-medium">{visitor.model}</span>.
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Each run stops at ${info.max_run_cost_usd.toFixed(2)} or {info.max_iterations} iterations.
          </p>
          <div className="mt-2 flex gap-3 text-xs">
            <button type="button" onClick={() => setOpen(true)} className="text-indigo-700 underline">
              Change
            </button>
            <button type="button" onClick={clear} className="text-slate-500 underline">
              Forget key
            </button>
          </div>
        </>
      ) : info.byok ? (
        <>
          <p className="text-slate-700">
            {info.live
              ? 'Runs use this server’s key. You can also use your own.'
              : 'This demo plays recorded runs. To convert your own screenshot, run it live with your API key.'}
          </p>
          <button
            type="button"
            onClick={() => setOpen(true)}
            className="mt-3 w-full rounded-lg border border-indigo-600 px-3 py-2 font-medium text-indigo-700 hover:bg-indigo-50"
          >
            Try live with your key
          </button>
        </>
      ) : (
        <p className="text-slate-600">This demo plays recorded runs only.</p>
      )}
      {open && <KeyDialog models={info.byok_models} maxCost={info.max_run_cost_usd} onClose={() => setOpen(false)} />}
    </div>
  )
}

function KeyDialog({
  models,
  maxCost,
  onClose,
}: {
  models: Record<string, string[]>
  maxCost: number
  onClose: () => void
}) {
  const current = useVisitorKey((s) => s.visitor)
  const save = useVisitorKey((s) => s.set)
  const providers = Object.keys(models)
  const [provider, setProvider] = useState(current?.provider ?? providers[0] ?? 'anthropic')
  const [model, setModel] = useState(current?.model ?? models[provider]?.[0] ?? '')
  const [key, setKey] = useState('')
  const [remember, setRemember] = useState(false)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const choose = (p: string) => {
    setProvider(p)
    setModel(models[p]?.[0] ?? '')
  }
  const trimmed = key.trim()

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="key-dialog-title"
        className="w-full max-w-md space-y-4 rounded-xl bg-white p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="key-dialog-title" className="text-lg font-semibold">
          Run live with your own key
        </h2>
        <fieldset className="space-y-1 text-sm">
          <legend className="text-slate-600">Provider</legend>
          <div className="flex gap-4">
            {providers.map((p) => (
              <label key={p} className="flex items-center gap-1.5">
                <input type="radio" name="provider" checked={provider === p} onChange={() => choose(p)} />
                {PROVIDER_LABELS[p] ?? p}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="block text-sm">
          <span className="text-slate-600">Model</span>
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2 py-1.5"
          >
            {(models[provider] ?? []).map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </label>
        <label className="block text-sm">
          <span className="text-slate-600">API key</span>
          <input
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={KEY_HINTS[provider] ?? ''}
            value={key}
            onChange={(e) => setKey(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono"
          />
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          Remember for this tab
        </label>
        <p className="text-xs leading-relaxed text-slate-500">
          The key is sent only with your run requests. The server checks it with a free call, keeps it in memory
          while your run works, and never stores, logs or traces it. Runs bill your account, up to $
          {maxCost.toFixed(2)} each at list price.
        </p>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
            Cancel
          </button>
          <button
            type="button"
            disabled={!trimmed || !model}
            onClick={() => {
              save({ provider, model, key: trimmed }, remember)
              onClose()
            }}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:bg-slate-300"
          >
            Use this key
          </button>
        </div>
      </div>
    </div>
  )
}
