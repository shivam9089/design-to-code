// Sample design used to produce data/samples/pricing.png (a test input for the agent).
// Regenerate with: cd renderer && npm run snapshot -- ../data/samples/pricing.tsx 1280 800

const tiers = [
  { name: 'Starter', price: '$0', blurb: 'For side projects', features: ['1 project', 'Community support', '1 GB storage'], cta: 'Start free', featured: false },
  { name: 'Pro', price: '$24', blurb: 'For growing teams', features: ['Unlimited projects', 'Priority support', '100 GB storage', 'Custom domains'], cta: 'Start 14-day trial', featured: true },
  { name: 'Enterprise', price: 'Custom', blurb: 'For large organizations', features: ['SSO & SCIM', 'Dedicated manager', 'Unlimited storage'], cta: 'Contact sales', featured: false },
]

function Check() {
  return (
    <svg viewBox="0 0 20 20" className="size-5 shrink-0 text-indigo-500" fill="currentColor" aria-hidden>
      <path fillRule="evenodd" d="M16.7 5.3a1 1 0 0 1 0 1.4l-8 8a1 1 0 0 1-1.4 0l-4-4a1 1 0 1 1 1.4-1.4L8 12.6l7.3-7.3a1 1 0 0 1 1.4 0Z" clipRule="evenodd" />
    </svg>
  )
}

export default function App() {
  return (
    <div className="h-[800px] w-[1280px] bg-slate-50 font-sans text-slate-900">
      <nav className="flex items-center justify-between px-16 py-6">
        <div className="flex items-center gap-2 text-lg font-bold">
          <span className="flex size-8 items-center justify-center rounded-lg bg-indigo-600 text-white">N</span>
          Nimbus
        </div>
        <div className="flex gap-8 text-sm text-slate-600">
          <span>Product</span><span>Pricing</span><span>Docs</span><span>Blog</span>
        </div>
        <button className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium">Sign in</button>
      </nav>

      <header className="mt-6 text-center">
        <p className="text-sm font-semibold uppercase tracking-wider text-indigo-600">Pricing</p>
        <h1 className="mt-2 text-4xl font-bold tracking-tight">Simple plans for every stage</h1>
        <p className="mt-3 text-slate-500">Start free. Upgrade when your team is ready.</p>
      </header>

      <div className="mx-auto mt-12 grid w-[1040px] grid-cols-3 gap-6">
        {tiers.map((t) => (
          <div
            key={t.name}
            className={`rounded-2xl p-8 ${t.featured ? 'bg-indigo-600 text-white shadow-xl shadow-indigo-200' : 'border border-slate-200 bg-white'}`}
          >
            <h2 className="text-lg font-semibold">{t.name}</h2>
            <p className={`mt-1 text-sm ${t.featured ? 'text-indigo-100' : 'text-slate-500'}`}>{t.blurb}</p>
            <p className="mt-6 text-4xl font-bold">
              {t.price}
              {t.price.startsWith('$') && <span className={`text-base font-medium ${t.featured ? 'text-indigo-100' : 'text-slate-500'}`}>/month</span>}
            </p>
            <ul className="mt-6 space-y-3 text-sm">
              {t.features.map((f) => (
                <li key={f} className="flex items-center gap-2">
                  <span className={t.featured ? 'text-white [&_svg]:text-white' : ''}><Check /></span>
                  {f}
                </li>
              ))}
            </ul>
            <button
              className={`mt-8 w-full rounded-lg py-2.5 text-sm font-semibold ${t.featured ? 'bg-white text-indigo-700' : 'bg-slate-900 text-white'}`}
            >
              {t.cta}
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}
