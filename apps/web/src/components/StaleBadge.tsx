import type { ReactNode } from "react";

/* The amber "Outdated" label next to data that is older than the demo date.
  children replaces the text, for example "Outdated (10 Mar 2026)". */
export default function StaleBadge({ children }: { children?: ReactNode }) {
  return (
    <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 text-xs font-medium whitespace-nowrap text-amber-800 dark:text-amber-200">
      {children ?? "Outdated"}
    </span>
  );
}
