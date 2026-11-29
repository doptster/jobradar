import Link from "next/link";
import { FitBadge } from "@/components/FitBadge";
import { moveApplication } from "@/lib/actions";
import { api, since, STATUS_LABEL, type Board, type Status } from "@/lib/api";

// Closed columns are collapsed into a compact strip to keep the board focused.
const CLOSED: Status[] = ["accepted", "rejected", "ghosted", "withdrawn"];

export default async function TrackerPage() {
  let board: Board = { columns: [] };
  let error: string | null = null;
  try {
    board = await api<Board>("/tracker/board");
  } catch (e) {
    error = String(e);
  }
  const open = board.columns.filter((c) => !CLOSED.includes(c.status));
  const closed = board.columns.filter((c) => CLOSED.includes(c.status));
  const total = board.columns.reduce((n, c) => n + c.items.length, 0);

  return (
    <section>
      <h1 className="text-2xl font-semibold">Tracker</h1>
      <p className="mt-1 text-sm text-fg-muted">{total} {total === 1 ? "application" : "applications"}. Save jobs from the Jobs page, then move them along.</p>
      {error && <p className="mt-4 text-sm text-red-500">API unreachable: {error}</p>}

      <div className="mt-4 flex snap-x gap-3 overflow-x-auto pb-3">
        {open.map((col) => (
          <div key={col.status} className="w-64 shrink-0 snap-start rounded-lg border border-border bg-surface-2/50 p-2">
            <h2 className="flex items-center justify-between px-1 pb-2 text-sm font-medium">
              {STATUS_LABEL[col.status]} <span className="text-fg-muted">{col.items.length}</span>
            </h2>
            <ul className="space-y-2">
              {col.items.map((a) => (
                <li key={a.id} className="rounded-md border border-border bg-surface p-3 text-sm">
                  <div className="flex items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <Link href={a.job ? `/jobs/${a.job.fingerprint}` : "#"} className="font-medium hover:text-accent">{a.job?.title ?? "Removed job"}</Link>
                      <p className="text-xs text-fg-muted">{a.job?.company} · {since(a.history.at(-1)?.at ?? a.created_at)}</p>
                    </div>
                    {a.job?.fit != null && <div className="scale-75"><FitBadge score={a.job.fit} /></div>}
                  </div>
                  {a.allowed.length > 0 && (
                    <form action={moveApplication} className="mt-2 flex gap-1">
                      <input type="hidden" name="id" value={a.id} />
                      <select name="to" defaultValue="" aria-label="Move to" className="min-w-0 flex-1 rounded border border-border bg-bg px-1 py-1 text-xs">
                        <option value="" disabled>Move to…</option>
                        {a.allowed.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                      </select>
                      <button className="rounded border border-border px-2 text-xs hover:bg-surface-2">Go</button>
                    </form>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {closed.map((col) => (
          <details key={col.status} className="rounded-lg border border-border bg-surface p-3 text-sm">
            <summary className="cursor-pointer font-medium">{STATUS_LABEL[col.status]} <span className="text-fg-muted">({col.items.length})</span></summary>
            <ul className="mt-2 space-y-1">
              {col.items.map((a) => (
                <li key={a.id} className="truncate text-fg-muted">{a.job?.title} · {a.job?.company}</li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </section>
  );
}
