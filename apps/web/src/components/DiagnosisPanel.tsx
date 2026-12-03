import Link from "next/link";
import { watchBoard } from "@/lib/actions";
import type { Diagnosis } from "@/lib/api";

/** "Why JobRadar didn't show this": shown on jobs you added yourself. */
export function DiagnosisPanel({ d, fp }: { d: Diagnosis; fp: string }) {
  return (
    <section className="mt-4 rounded-lg border border-accent/40 bg-accent/5 p-4">
      <h2 className="font-medium">{d.in_list ? "This job was already in your list" : "Why JobRadar didn't show this"}</h2>
      <ul className="mt-2 space-y-2 text-sm">
        {d.reasons.filter((r) => r.code !== "in_list").map((r) => (
          <li key={r.code}>
            <span>{r.text}</span>
            {r.fix && <span className="block text-fg-muted">{r.fix_href ? <Link className="text-accent" href={r.fix_href}>{r.fix}</Link> : r.fix}</span>}
          </li>
        ))}
        {d.reasons.length === 0 && <li>Nothing would have stopped it; it may simply be newer than your last crawl.</li>}
      </ul>
      {d.board && (
        <form action={watchBoard} className="mt-3">
          <input type="hidden" name="ats" value={d.board.ats} />
          <input type="hidden" name="board" value={d.board.board} />
          <input type="hidden" name="fp" value={fp} />
          <button className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white">Watch this company on {d.board.ats} ({d.board.jobs} jobs)</button>
        </form>
      )}
      {d.apply_now && <p className="mt-2 text-sm text-good">It clears your Apply-now bar.</p>}
    </section>
  );
}
