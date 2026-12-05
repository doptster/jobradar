import type { Ghost } from "@/lib/api";

/** "May not be active": stale or standing-ad signs, with the reasons. Never hides the job. */
export function GhostBadge({ g, long = false }: { g?: Ghost | null; long?: boolean }) {
  if (!g) return null;
  const why = g.reasons.join("; ");
  return (
    <span className="rounded-full bg-slate-500/15 px-2 py-0.5 text-xs text-slate-700 dark:text-slate-300" title={`Signs it may not be active: ${why}. Check it's still open before spending time on it.`} data-ghost>
      {g.label}{long ? `: ${why}` : ""}
    </span>
  );
}
