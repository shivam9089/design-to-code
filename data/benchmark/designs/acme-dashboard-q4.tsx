// Benchmark: a second Acme screen with the same layout as acme-dashboard but other content, so a
// saved run of acme-dashboard is a useful few-shot example for it (the "flywheel" ablation).
import { ArrowDownRight, ArrowUpRight, BarChart3, Home, Settings, Users } from "lucide-react";

const stats = [
  { label: "Quarterly revenue", value: "$151,900", change: 8.2 },
  { label: "Open tickets", value: "64", change: -12.5 },
  { label: "NPS", value: "52", change: 4.0 },
];

const rows = [
  { name: "Stark Logistics", plan: "Business", seats: 95, status: "Active" },
  { name: "Wayne Analytics", plan: "Starter", seats: 20, status: "Trial" },
  { name: "Hooli", plan: "Business", seats: 64, status: "Active" },
  { name: "Cyberdyne Labs", plan: "Enterprise", seats: 410, status: "Active" },
];

export default function App() {
  return (
    <div className="flex h-[800px] w-[1280px] bg-[#fafaf9] font-sans text-[#1c1917]">
      <aside className="flex w-[240px] flex-col gap-1 border-r border-[#e7e5e4] bg-white p-4">
        <div className="mb-6 flex items-center gap-2 px-2">
          <div className="size-8 rounded-[10px] bg-[#0d9488]" />
          <span className="text-lg font-semibold">Acme</span>
        </div>
        {[
          [Home, "Q4 summary", true],
          [BarChart3, "Reports", false],
          [Users, "Customers", false],
          [Settings, "Settings", false],
        ].map(([Icon, label, active]) => {
          const I = Icon as typeof Home;
          return (
            <div
              key={label as string}
              className={`flex h-10 items-center gap-3 rounded-[12px] px-3 text-sm ${
                active ? "bg-[#f0fdfa] font-medium text-[#0f766e]" : "text-[#44403c]"
              }`}
            >
              <I className="size-4" />
              {label as string}
            </div>
          );
        })}
      </aside>

      <main className="flex-1 p-10">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-[28px] font-bold tracking-tight">Q4 summary</h1>
            <p className="mt-1 text-sm text-[#78716c]">October to December, compared with Q3.</p>
          </div>
          <button className="h-11 rounded-full bg-[#0d9488] px-6 text-sm font-semibold text-white">
            Export report
          </button>
        </div>

        <div className="mt-8 grid grid-cols-3 gap-6">
          {stats.map((s) => (
            <div
              key={s.label}
              className="rounded-[16px] border border-[#e7e5e4] bg-white p-5 shadow-[0_1px_2px_rgb(28_25_23/0.06),0_8px_24px_rgb(28_25_23/0.06)]"
            >
              <p className="text-sm text-[#78716c]">{s.label}</p>
              <p className="mt-2 text-[22px] font-semibold">{s.value}</p>
              <p
                className={`mt-2 inline-flex items-center gap-1 text-xs font-medium ${
                  s.change >= 0 ? "text-[#0f766e]" : "text-[#dc2626]"
                }`}
              >
                {s.change >= 0 ? <ArrowUpRight className="size-3.5" /> : <ArrowDownRight className="size-3.5" />}
                {Math.abs(s.change)}%
              </p>
            </div>
          ))}
        </div>

        <div className="mt-8 overflow-hidden rounded-[16px] border border-[#e7e5e4] bg-white">
          <div className="flex items-center justify-between border-b border-[#e7e5e4] px-6 py-4">
            <h2 className="font-semibold">Largest renewals</h2>
            <span className="inline-flex h-6 items-center rounded-full bg-[#f0fdfa] px-2.5 text-xs font-medium text-[#0f766e]">
              Due in 30 days
            </span>
          </div>
          <table className="w-full text-sm">
            <thead className="bg-[#f5f5f4] text-left text-[#78716c]">
              <tr>
                <th className="px-6 py-3 font-medium">Company</th>
                <th className="px-6 py-3 font-medium">Plan</th>
                <th className="px-6 py-3 font-medium">Seats</th>
                <th className="px-6 py-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.name} className="border-t border-[#e7e5e4]">
                  <td className="px-6 py-3.5 font-medium">{r.name}</td>
                  <td className="px-6 py-3.5 text-[#44403c]">{r.plan}</td>
                  <td className="px-6 py-3.5 text-[#44403c]">{r.seats}</td>
                  <td className="px-6 py-3.5">
                    <span
                      className={`inline-flex h-6 items-center rounded-full px-2.5 text-xs font-medium ${
                        r.status === "Active" ? "bg-[#f0fdfa] text-[#0f766e]" : "bg-[#fef3c7] text-[#92400e]"
                      }`}
                    >
                      {r.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </main>
    </div>
  );
}
