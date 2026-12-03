import type { TokenUsage, TokensInfo } from '../../api/runs.ts'

const MATCH: Record<string, { label: string; className: string }> = {
  exact: { label: 'match', className: 'bg-emerald-50 text-emerald-700' },
  near: { label: 'close', className: 'bg-amber-50 text-amber-700' },
  none: { label: 'no token', className: 'bg-slate-100 text-slate-500' },
}

function Swatch({ hex, title }: { hex: string; title?: string }) {
  return (
    <span
      className="inline-block size-4 shrink-0 rounded border border-slate-300 align-middle"
      style={{ backgroundColor: hex }}
      title={title ?? hex}
    />
  )
}

/** The extract_tokens step: measured colors and, with a design system, the token each one maps to. */
export function TokensView({ tokens, usage }: { tokens: TokensInfo; usage?: TokenUsage | null }) {
  const ds = tokens.design_system
  return (
    <section aria-label="Colors and tokens" className="space-y-3 text-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
        {ds ? `Design system · ${ds.name}` : 'Measured colors'}
      </h3>

      <div className="flex h-6 overflow-hidden rounded-md border border-slate-200" aria-label="Measured palette">
        {tokens.palette.map((s) => (
          <div
            key={s.hex}
            style={{ backgroundColor: s.hex, flexGrow: s.share }}
            title={`${s.hex} · ${Math.round(s.share * 100)}%`}
          />
        ))}
      </div>

      {ds && (
        <table className="w-full text-xs">
          <thead className="text-left text-slate-400">
            <tr>
              <th className="py-1 font-normal">In the screenshot</th>
              <th className="py-1 font-normal">Token</th>
              <th className="py-1 text-right font-normal">ΔE</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {tokens.mapping.map((m) => (
              <tr key={m.hex}>
                <td className="py-1.5">
                  <span className="flex items-center gap-2">
                    <Swatch hex={m.hex} />
                    <span className="font-mono">{m.hex}</span>
                    <span className="truncate text-slate-400" title={m.usage}>
                      {m.usage}
                      {m.source === 'estimated' && ' (estimated)'}
                    </span>
                  </span>
                </td>
                <td className="py-1.5">
                  {m.token && m.match !== 'none' ? (
                    <span className="flex items-center gap-2">
                      <Swatch hex={m.token_hex ?? m.hex} />
                      <span className="font-mono">{m.token}</span>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] ${MATCH[m.match].className}`}>
                        {MATCH[m.match].label}
                      </span>
                    </span>
                  ) : (
                    <span className={`rounded px-1.5 py-0.5 text-[10px] ${MATCH.none.className}`}>no token</span>
                  )}
                </td>
                <td className="py-1.5 text-right tabular-nums text-slate-500">{m.delta_e ?? '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {usage && usage.total > 0 && (
        <p className="text-xs text-slate-600" data-testid="token-adherence">
          Token use in this iteration:{' '}
          <span className="font-semibold">{Math.round((usage.adherence ?? 0) * 100)}%</span> of {usage.total} color
          classes ({usage.token} token, {usage.theme} theme, {usage.arbitrary} arbitrary, {usage.palette} stock
          Tailwind)
          {usage.off_system.length > 0 && (
            <span className="text-slate-400"> · off-system: {usage.off_system.join(', ')}</span>
          )}
        </p>
      )}
    </section>
  )
}
