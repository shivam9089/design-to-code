// Benchmark: dark-theme analytics dashboard with a bar chart drawn in divs (1280×800).
const bars = [42, 58, 51, 66, 72, 61, 80, 77, 69, 88, 93, 85];
const months = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];

export default function App() {
  return (
    <div className="h-[800px] w-[1280px] bg-zinc-950 p-10 font-sans text-zinc-100">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm text-zinc-400">Analytics</p>
          <h1 className="text-3xl font-semibold">Traffic overview</h1>
        </div>
        <div className="flex rounded-lg bg-zinc-900 p-1 text-sm">
          {["7d", "30d", "12m"].map((r) => (
            <span key={r} className={`rounded-md px-3 py-1.5 ${r === "12m" ? "bg-zinc-700 font-medium" : "text-zinc-400"}`}>{r}</span>
          ))}
        </div>
      </div>

      <div className="mt-8 grid grid-cols-4 gap-5">
        {[
          ["Visitors", "1.2M", "+14%"],
          ["Sign-ups", "38,420", "+9%"],
          ["Conversion", "3.2%", "+0.4 pt"],
          ["Bounce rate", "41%", "−2 pt"],
        ].map(([label, value, delta]) => (
          <div key={label} className="rounded-xl border border-zinc-800 bg-zinc-900 p-5">
            <p className="text-sm text-zinc-400">{label}</p>
            <p className="mt-2 text-2xl font-semibold">{value}</p>
            <p className="mt-1 text-xs font-medium text-lime-400">{delta}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 rounded-xl border border-zinc-800 bg-zinc-900 p-6">
        <div className="flex items-center justify-between">
          <h2 className="font-medium">Monthly visitors</h2>
          <span className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="size-2 rounded-full bg-lime-400" /> 2026
          </span>
        </div>
        <div className="mt-6 flex h-64 items-end gap-4">
          {bars.map((h, i) => (
            <div key={i} className="flex flex-1 flex-col items-center gap-2">
              <div className={`w-full rounded-t-md ${i === 10 ? "bg-lime-400" : "bg-zinc-700"}`} style={{ height: `${h * 2.4}px` }} />
              <span className="text-xs text-zinc-500">{months[i]}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
