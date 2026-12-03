import type { Urgency } from "@/lib/api";

/** "Reposted 3×, open 9 weeks": the company may be struggling to fill it. */
export function UrgencyBadge({ u }: { u?: Urgency | null }) {
  if (!u) return null;
  return (
    <span
      className="rounded-full bg-amber-500/15 px-2 py-0.5 text-xs text-amber-700 dark:text-amber-300"
      title="Hard to fill: reposted or open a long time. Ask why on the call; it also gives you room on salary."
    >
      {u.label}
    </span>
  );
}
