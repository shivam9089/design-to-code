import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { answerQuestions, assetUrl, type ClarifyQuestion } from '../../api/runs.ts'
import { useRunStore } from '../run/runStore.ts'

const OTHER = '\u0000other'

function RegionThumb({ runId, q }: { runId: string; q: ClarifyQuestion }) {
  const r = q.region
  return (
    <div className="relative w-40 shrink-0 overflow-hidden rounded border border-slate-200">
      <img src={assetUrl(runId, 'reference.png')} alt="Where the question applies" className="block w-full" />
      <div
        className="absolute border-2 border-violet-600 bg-violet-500/20"
        style={{ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.width * 100}%`, height: `${r.height * 100}%` }}
      />
    </div>
  )
}

/** The run paused after the analysis: questions about what the screenshot leaves open. */
export function ClarifyPanel() {
  const runId = useRunStore((s) => s.runId)
  const pending = useRunStore((s) => s.pending)
  const questions = pending?.kind === 'clarify' ? pending.questions : []
  const [choice, setChoice] = useState<Record<number, string>>({})
  const [other, setOther] = useState<Record<number, string>>({})
  const send = useMutation({ mutationFn: (answers: (string | null)[]) => answerQuestions(runId!, answers) })

  if (!runId || pending?.kind !== 'clarify') return null

  const answers = questions.map((q, i) => {
    const c = choice[i] ?? q.default
    return c === OTHER ? other[i]?.trim() || null : c
  })

  return (
    <section
      aria-label="Questions about the design"
      className="space-y-4 rounded-xl border border-violet-200 bg-violet-50/50 p-5 text-sm"
    >
      <div>
        <h2 className="font-semibold text-violet-900">A few questions before generating</h2>
        <p className="text-xs text-violet-800/80">
          The analysis found {questions.length === 1 ? 'one thing' : `${questions.length} things`} the screenshot
          leaves open. The suggested answer is preselected.
        </p>
      </div>
      <ol className="space-y-4">
        {questions.map((q, i) => (
          <li key={i} className="flex gap-4 rounded-lg border border-slate-200 bg-white p-3">
            <RegionThumb runId={runId} q={q} />
            <fieldset className="min-w-0 flex-1 space-y-1.5">
              <legend className="mb-1 font-medium">{q.question}</legend>
              {[...q.options, OTHER].map((opt) => (
                <label key={opt} className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name={`q${i}`}
                    checked={(choice[i] ?? q.default) === opt}
                    onChange={() => setChoice({ ...choice, [i]: opt })}
                  />
                  {opt === OTHER ? (
                    <input
                      aria-label={`Other answer to: ${q.question}`}
                      placeholder="Other…"
                      value={other[i] ?? ''}
                      onFocus={() => setChoice({ ...choice, [i]: OTHER })}
                      onChange={(e) => {
                        setOther({ ...other, [i]: e.target.value })
                        setChoice({ ...choice, [i]: OTHER })
                      }}
                      className="w-full rounded border border-slate-300 px-2 py-0.5 text-sm"
                    />
                  ) : (
                    <span>
                      {opt}
                      {opt === q.default && <span className="ml-1 text-xs text-slate-400">(suggested)</span>}
                    </span>
                  )}
                </label>
              ))}
            </fieldset>
          </li>
        ))}
      </ol>
      <div className="flex items-center gap-3">
        <button
          type="button"
          disabled={send.isPending || send.isSuccess}
          onClick={() => send.mutate(answers)}
          className="rounded-lg bg-violet-600 px-4 py-2 font-medium text-white hover:bg-violet-500 disabled:opacity-50"
        >
          Continue
        </button>
        <button
          type="button"
          disabled={send.isPending || send.isSuccess}
          onClick={() => send.mutate(questions.map(() => null))}
          className="text-sm text-slate-600 underline disabled:opacity-50"
        >
          Use the suggestions
        </button>
        {send.error && <span className="text-xs text-rose-600">{send.error.message}</span>}
      </div>
    </section>
  )
}
