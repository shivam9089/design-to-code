// Benchmark: kanban board with three columns of cards (1280×800).
const columns = [
  { title: "To do", color: "bg-slate-400", cards: [["Audit onboarding emails", "Marketing", 2], ["Draft Q1 roadmap", "Product", 5], ["Fix flaky login test", "Engineering", 1]] },
  { title: "In progress", color: "bg-amber-400", cards: [["Pricing page redesign", "Design", 3], ["Migrate billing to v2 API", "Engineering", 8]] },
  { title: "Done", color: "bg-emerald-500", cards: [["Customer interview notes", "Research", 2], ["SOC 2 evidence upload", "Security", 3], ["Holiday support rota", "Support", 1]] },
] as const;

const tagColor: Record<string, string> = {
  Marketing: "bg-pink-100 text-pink-700",
  Product: "bg-blue-100 text-blue-700",
  Engineering: "bg-violet-100 text-violet-700",
  Design: "bg-orange-100 text-orange-700",
  Research: "bg-cyan-100 text-cyan-700",
  Security: "bg-red-100 text-red-700",
  Support: "bg-lime-100 text-lime-700",
};

export default function App() {
  return (
    <div className="h-[800px] w-[1280px] bg-slate-100 p-8 font-sans text-slate-900">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Sprint 42</h1>
        <div className="flex items-center gap-3">
          <div className="flex -space-x-2">
            {["bg-rose-400", "bg-sky-400", "bg-amber-400", "bg-emerald-400"].map((c) => (
              <span key={c} className={`size-8 rounded-full border-2 border-slate-100 ${c}`} />
            ))}
          </div>
          <button className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white">+ New task</button>
        </div>
      </div>
      <div className="mt-8 grid grid-cols-3 gap-6">
        {columns.map((col) => (
          <div key={col.title} className="rounded-xl bg-slate-200/70 p-4">
            <div className="mb-4 flex items-center gap-2 text-sm font-semibold">
              <span className={`size-2.5 rounded-full ${col.color}`} />
              {col.title}
              <span className="ml-auto rounded-full bg-white px-2 text-xs text-slate-500">{col.cards.length}</span>
            </div>
            <div className="space-y-3">
              {col.cards.map(([title, tag, points]) => (
                <div key={title} className="rounded-lg bg-white p-4 shadow-sm">
                  <span className={`rounded px-2 py-0.5 text-xs font-medium ${tagColor[tag]}`}>{tag}</span>
                  <p className="mt-3 font-medium">{title}</p>
                  <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
                    <span>{points} pts</span>
                    <span className="size-6 rounded-full bg-slate-300" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
