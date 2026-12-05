import { markNotForMe, undoNotForMe } from "@/lib/actions";
import type { JobFeedback } from "@/lib/api";

/** A small "Not for me" menu: pick a reason and the job is hidden (undo on its page). */
export function NotForMe({ fp, reasons, compact = false }: { fp: string; reasons: Record<string, string>; compact?: boolean }) {
  return (
    <details className="relative inline-block" data-not-for-me>
      <summary className={`cursor-pointer list-none rounded-md border border-border text-fg-muted hover:bg-surface-2 ${compact ? "px-2 py-0.5 text-xs" : "px-3 py-1.5 text-sm"}`}>Not for me</summary>
      <div className="absolute right-0 z-20 mt-1 w-56 rounded-md border border-border bg-surface p-1 shadow-lg">
        <p className="px-2 py-1 text-xs text-fg-muted">Why? It&apos;s hidden, and JobRadar learns from it.</p>
        {Object.entries(reasons).map(([k, label]) => (
          <form key={k} action={markNotForMe}>
            <input type="hidden" name="fp" value={fp} />
            <input type="hidden" name="reason" value={k} />
            <button className="w-full rounded px-2 py-1 text-left text-sm hover:bg-surface-2" data-reason={k}>{label}</button>
          </form>
        ))}
      </div>
    </details>
  );
}

/** On a job you marked: what you said, and Undo. */
export function NotForMeBanner({ fp, fb, reasons }: { fp: string; fb: JobFeedback["feedback"]; reasons: Record<string, string> }) {
  if (!fb) return null;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-border bg-surface-2 px-3 py-2 text-sm" id="not-for-me-banner">
      <span>You marked this <b>Not for me</b>: {(reasons[fb.reason] ?? fb.reason).toLowerCase()}. It&apos;s hidden from your list.</span>
      <form action={undoNotForMe}>
        <input type="hidden" name="fp" value={fp} />
        <button className="rounded-md border border-border px-2 py-0.5 text-xs hover:bg-surface">Undo</button>
      </form>
    </div>
  );
}
