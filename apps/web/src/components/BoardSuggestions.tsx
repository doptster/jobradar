import { dismissSuggestedBoard, watchSuggestedBoard } from "@/lib/actions";
import type { BoardSuggestion } from "@/lib/api";

const ATS: Record<string, string> = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby", smartrecruiters: "SmartRecruiters", workday: "Workday", successfactors: "SuccessFactors" };

/** Boards found for companies whose jobs reached you by email or that you added. */
export function BoardSuggestions({ items }: { items: BoardSuggestion[] }) {
  if (!items.length) return null;
  return (
    <div id="boards-found" className="rounded-lg border border-accent/40 bg-accent/5 p-4 text-sm">
      <h2 className="font-medium">Job boards found for companies you&apos;ve seen</h2>
      <p className="mt-1 text-fg-muted">
        These companies reached you through alert emails or jobs you added. Watching a board means every crawl picks up all their jobs, not
        just the ones an alert happens to show.
      </p>
      <ul className="mt-3 divide-y divide-border">
        {items.map((b) => (
          <li key={b.key} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span>
              <b>{b.company}</b> on {ATS[b.ats] ?? b.ats}: {b.jobs} open job{b.jobs === 1 ? "" : "s"}
              <span className="text-fg-muted"> · you&apos;ve seen {b.seen}</span>
            </span>
            <span className="flex gap-2">
              <form action={watchSuggestedBoard}>
                <input type="hidden" name="ats" value={b.ats} />
                <input type="hidden" name="board" value={b.board} />
                <button className="rounded-md bg-accent px-3 py-1 font-medium text-white">Watch</button>
              </form>
              <form action={dismissSuggestedBoard}>
                <input type="hidden" name="key" value={b.key} />
                <button className="rounded-md border border-border px-3 py-1 hover:bg-surface-2">Not interested</button>
              </form>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
