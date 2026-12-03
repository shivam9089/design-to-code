/** KPI tile for dashboards: label, big value, and a change vs. the previous period (green up, red down). */
import { ArrowDownRight, ArrowUpRight } from "lucide-react";

export interface StatCardProps {
  label: string;
  value: string;
  change: number; // percent, e.g. 12.5 or -3
}

export function StatCard({ label, value, change }: StatCardProps) {
  const up = change >= 0;
  return (
    <div className="rounded-card border border-sand-200 bg-surface p-5 shadow-card">
      <p className="text-sm text-ink-500">{label}</p>
      <p className="mt-2 text-title font-semibold text-ink-900">{value}</p>
      <p className={`mt-2 inline-flex items-center gap-1 text-xs font-medium ${up ? "text-brand-700" : "text-red-600"}`}>
        {up ? <ArrowUpRight className="size-3.5" /> : <ArrowDownRight className="size-3.5" />}
        {Math.abs(change)}%
      </p>
    </div>
  );
}
