// Benchmark: mobile profile screen with stats and a list (390×844).
import { Bell, ChevronRight, CreditCard, HelpCircle, LogOut, Shield } from "lucide-react";

export default function App() {
  return (
    <div className="h-[844px] w-[390px] bg-slate-100 font-sans text-slate-900">
      <div className="rounded-b-[32px] bg-indigo-600 px-6 pb-8 pt-14 text-white">
        <div className="flex items-center gap-4">
          <div className="flex size-16 items-center justify-center rounded-full bg-white/20 text-2xl font-semibold">AK</div>
          <div>
            <p className="text-xl font-semibold">Arjun Kapoor</p>
            <p className="text-sm text-indigo-200">arjun.k@example.com</p>
          </div>
        </div>
        <div className="mt-6 grid grid-cols-3 rounded-2xl bg-white/10 py-3 text-center">
          {[["24", "Trips"], ["4.9", "Rating"], ["2 yr", "Member"]].map(([v, l]) => (
            <div key={l}>
              <p className="text-lg font-semibold">{v}</p>
              <p className="text-xs text-indigo-200">{l}</p>
            </div>
          ))}
        </div>
      </div>
      <div className="mx-4 mt-6 overflow-hidden rounded-2xl bg-white">
        {[
          [Bell, "Notifications", "On"],
          [CreditCard, "Payment methods", "2 cards"],
          [Shield, "Privacy & security", ""],
          [HelpCircle, "Help center", ""],
        ].map(([Icon, label, value]) => {
          const I = Icon as typeof Bell;
          return (
            <div key={label as string} className="flex items-center gap-3 border-b border-slate-100 px-4 py-4 last:border-0">
              <span className="flex size-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><I className="size-5" /></span>
              <span className="flex-1 font-medium">{label as string}</span>
              <span className="text-sm text-slate-400">{value as string}</span>
              <ChevronRight className="size-4 text-slate-400" />
            </div>
          );
        })}
      </div>
      <button className="mx-4 mt-4 flex w-[358px] items-center justify-center gap-2 rounded-2xl bg-white py-4 font-medium text-red-600">
        <LogOut className="size-5" /> Log out
      </button>
      <p className="mt-6 text-center text-xs text-slate-400">Version 3.14.0</p>
    </div>
  );
}
