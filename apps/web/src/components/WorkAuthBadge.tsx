import type { WorkAuth } from "@/lib/api";

const TONE: Record<string, string> = {
  citizen_pr_only: "bg-red-500/10 text-red-600 dark:text-red-400",
  no_sponsorship: "bg-red-500/10 text-red-600 dark:text-red-400",
  prefers_local: "bg-ok/15 text-ok",
};

/** "Citizens / PR only", "No visa sponsorship" or "Prefers local candidates", with the JD's words. */
export function WorkAuthBadge({ wa, country }: { wa: WorkAuth | null | undefined; country?: string }) {
  if (!wa) return null;
  return (
    <span title={`The job says: “${wa.quote}”`} className={`inline-block rounded-full px-2 py-0.5 text-xs ${TONE[wa.flag] ?? "bg-surface-2"}`}>
      {country ? `${country}: ` : ""}{wa.label}
    </span>
  );
}
