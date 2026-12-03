/** Small rounded label (status, "Popular", "New"). Tone "brand" (default) or "accent". */
import type { ReactNode } from "react";

export interface PillProps {
  children: ReactNode;
  tone?: "brand" | "accent";
}

export function Pill({ children, tone = "brand" }: PillProps) {
  const tones = {
    brand: "bg-brand-50 text-brand-700",
    accent: "bg-accent/15 text-ink-900",
  };
  return (
    <span className={`inline-flex h-6 items-center rounded-pill px-2.5 text-xs font-medium ${tones[tone]}`}>
      {children}
    </span>
  );
}
