// Benchmark: long-form article page with a serif body and a sidebar (1280×800).
export default function App() {
  return (
    <div className="h-[800px] w-[1280px] overflow-hidden bg-[#fffdf8] font-sans text-stone-900">
      <header className="flex items-center justify-between border-b border-stone-200 px-20 py-5">
        <span className="font-serif text-2xl font-bold italic">The Field Notes</span>
        <div className="flex gap-8 text-sm text-stone-600">
          <span>Essays</span><span>Interviews</span><span>Archive</span><span>Subscribe</span>
        </div>
      </header>
      <div className="flex gap-16 px-20 pt-12">
        <article className="w-[720px]">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-rose-700">Essay · 9 min read</p>
          <h1 className="mt-4 font-serif text-5xl font-bold leading-tight">
            What a hundred-year-old orchard taught me about patience
          </h1>
          <div className="mt-6 flex items-center gap-3 text-sm text-stone-500">
            <div className="size-9 rounded-full bg-rose-200" />
            <span className="font-medium text-stone-800">Elif Kaya</span>·<span>November 18, 2026</span>
          </div>
          <div className="mt-8 h-56 rounded-md bg-gradient-to-br from-amber-200 via-rose-200 to-stone-300" />
          <p className="mt-8 font-serif text-lg leading-8 text-stone-700">
            The first winter, I pruned too much. Every branch that looked unruly came off, and in
            spring the trees answered with a flush of leaves and almost no fruit. The orchard keeper
            next door laughed, kindly, and told me the trees would forgive me in three years.
          </p>
        </article>
        <aside className="w-[300px] pt-2">
          <div className="rounded-md border border-stone-200 p-5">
            <h2 className="font-serif text-lg font-bold">Get the weekly letter</h2>
            <p className="mt-2 text-sm text-stone-600">One essay every Sunday. No ads, ever.</p>
            <div className="mt-4 h-10 rounded border border-stone-300 bg-white px-3 text-sm leading-10 text-stone-400">you@example.com</div>
            <button className="mt-3 h-10 w-full rounded bg-rose-700 text-sm font-semibold text-white">Subscribe</button>
          </div>
          <h3 className="mt-8 text-xs font-semibold uppercase tracking-[0.2em] text-stone-500">Most read</h3>
          <ol className="mt-3 space-y-4">
            {["The quiet economics of seed libraries", "Notes from a fire lookout", "Why we still mend nets by hand"].map((t, i) => (
              <li key={t} className="flex gap-3">
                <span className="font-serif text-2xl font-bold text-rose-300">{i + 1}</span>
                <span className="font-serif font-semibold leading-snug">{t}</span>
              </li>
            ))}
          </ol>
        </aside>
      </div>
    </div>
  );
}
