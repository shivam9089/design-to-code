/**
 * Pricing plan card: name, price per period, feature list with check marks, and a call to action.
 * `highlighted` gives the recommended plan a brand border and a "Popular" pill.
 */
import { Check } from "lucide-react";
import { Pill } from "./Pill";

export interface PlanCardProps {
  name: string;
  price: string;
  period?: string;
  description?: string;
  features: string[];
  cta: string;
  highlighted?: boolean;
}

export function PlanCard({ name, price, period = "/month", description, features, cta, highlighted }: PlanCardProps) {
  return (
    <div
      className={`flex flex-col rounded-card bg-surface p-6 shadow-card border ${
        highlighted ? "border-brand-600 border-2" : "border-sand-200"
      }`}
    >
      <div className="flex items-center justify-between">
        <h3 className="text-title font-semibold text-ink-900">{name}</h3>
        {highlighted && <Pill>Popular</Pill>}
      </div>
      {description && <p className="mt-1 text-sm text-ink-500">{description}</p>}
      <p className="mt-4 flex items-baseline gap-1">
        <span className="text-display font-bold tracking-tight text-ink-900">{price}</span>
        <span className="text-sm text-ink-500">{period}</span>
      </p>
      <ul className="mt-6 flex flex-col gap-3">
        {features.map((f) => (
          <li key={f} className="flex items-center gap-2 text-sm text-ink-700">
            <Check className="size-4 text-brand-600" />
            {f}
          </li>
        ))}
      </ul>
      <button
        className={`mt-8 h-11 rounded-pill text-sm font-semibold ${
          highlighted ? "bg-brand-600 text-white" : "bg-sand-100 text-ink-900"
        }`}
      >
        {cta}
      </button>
    </div>
  );
}
