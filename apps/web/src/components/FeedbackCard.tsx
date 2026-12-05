import { applyFeedbackSuggestion } from "@/lib/actions";
import type { FeedbackSummary } from "@/lib/api";

/** What your "Not for me" choices suggest, and how close JobRadar is to learning from them. */
export function FeedbackCard({ f }: { f: FeedbackSummary }) {
  const marked = Object.values(f.counts).reduce((a, b) => a + b, 0);
  const l = f.learning;
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4" id="feedback">
      <div>
        <h2 className="font-semibold">Your “Not for me” choices</h2>
        <p className="text-xs text-fg-muted">Mark jobs <b>Not for me</b> from the list or a job page. They&apos;re hidden, and repeated reasons turn into suggestions here.</p>
      </div>
      {marked > 0 ? (
        <p className="text-sm">
          {marked} marked:{" "}
          {Object.entries(f.counts).sort((a, b) => b[1] - a[1]).map(([k, n], i) => <span key={k}>{i ? ", " : ""}{(f.reasons[k] ?? k).toLowerCase()} {n}×</span>)}
        </p>
      ) : <p className="text-sm text-fg-muted">None yet.</p>}
      {f.suggestions.length > 0 && (
        <ul className="space-y-1.5">
          {f.suggestions.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-2 text-sm" data-feedback-suggestion={s.id}>
              <span>{s.text}</span>
              <form action={applyFeedbackSuggestion}>
                <input type="hidden" name="id" value={s.id} />
                <button className="rounded-md bg-accent px-2 py-0.5 text-xs font-medium text-white">Yes, do it</button>
              </form>
            </li>
          ))}
        </ul>
      )}
      <p className="text-sm text-fg-muted" id="learning-status">
        {!f.on ? "Learning from your choices is off (Dealbreakers card above)." : l.active
          ? `Learning from your ${l.liked + l.disliked} choices (${l.liked} saved, ${l.disliked} not for me): fit scores move by up to ±10, and each says so.`
          : `Learning starts after ${l.needed} more choices (${l.liked} saved, ${l.disliked} not for me so far; it needs 30, with at least 5 of each).`}
      </p>
    </div>
  );
}
