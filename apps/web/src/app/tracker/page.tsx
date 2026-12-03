import Link from "next/link";
import { FitBadge } from "@/components/FitBadge";
import { acceptInbox, dismissInbox, moveApplication } from "@/lib/actions";
import { api, since, STATUS_LABEL, type Board, type EmailStatus, type InboxItem, type Reminder, type Status } from "@/lib/api";

// Closed columns are collapsed into a compact strip to keep the board focused.
const CLOSED: Status[] = ["accepted", "rejected", "ghosted", "withdrawn"];

export default async function TrackerPage() {
  let board: Board = { columns: [] };
  let inbox: InboxItem[] = [];
  let mail: EmailStatus | null = null;
  let reminders: Reminder[] = [];
  let error: string | null = null;
  try {
    [board, inbox, mail, reminders] = await Promise.all([
      api<Board>("/tracker/board"), api<InboxItem[]>("/inbox").catch(() => []),
      api<EmailStatus>("/email/status").catch(() => null),
      api<Reminder[]>("/tracker/reminders").catch(() => []),
    ]);
  } catch (e) {
    error = String(e);
  }
  const open = board.columns.filter((c) => !CLOSED.includes(c.status));
  const closed = board.columns.filter((c) => CLOSED.includes(c.status));
  const total = board.columns.reduce((n, c) => n + c.items.length, 0);
  const byId = new Map(board.columns.flatMap((c) => c.items.map((a) => [a.id, a] as const)));

  return (
    <section>
      <h1 className="text-2xl font-semibold">Tracker</h1>
      <p className="mt-1 text-sm text-fg-muted">{total} {total === 1 ? "application" : "applications"}. Save jobs from the Jobs page, then move them along.</p>
      {error && <p className="mt-4 text-sm text-red-500">API unreachable: {error}</p>}

      {reminders.length > 0 && (
        <section className="mt-4 rounded-lg border border-amber-500/40 bg-amber-500/5 p-4">
          <h2 className="font-medium">To do <span className="text-fg-muted">({reminders.length})</span></h2>
          <ul className="mt-2 space-y-2">
            {reminders.map((r) => {
              const a = byId.get(r.application_id);
              return (
                <li key={r.application_id + r.kind} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface p-3 text-sm">
                  <div className="min-w-0">
                    <p>{r.text}</p>
                    {a?.job && <p className="truncate text-xs text-fg-muted">{a.job.title}</p>}
                  </div>
                  <div className="flex gap-2">
                    {r.suggest_status && a?.allowed.includes(r.suggest_status) && (
                      <form action={moveApplication}>
                        <input type="hidden" name="id" value={r.application_id} />
                        <input type="hidden" name="to" value={r.suggest_status} />
                        <button className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Mark {STATUS_LABEL[r.suggest_status].toLowerCase()}</button>
                      </form>
                    )}
                    <Link href={r.kind === "interview" && a?.job ? `/jobs/${a.job.fingerprint}` : `/tracker/${r.application_id}`} className="rounded-md bg-accent px-3 py-1.5 text-white">
                      {r.kind === "interview" ? "Open prep" : "Open"}
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {inbox.length > 0 && (
        <section className="mt-4 rounded-lg border border-accent/40 bg-accent/5 p-4">
          <h2 className="font-medium">From your email <span className="text-fg-muted">({inbox.length})</span></h2>
          <p className="text-xs text-fg-muted">Suggested updates. Nothing changes until you accept.</p>
          <ul className="mt-2 space-y-2">
            {inbox.map((m) => (
              <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-surface p-3 text-sm">
                <div className="min-w-0">
                  <p>{m.reason} → move to <b>{m.proposed_status ? STATUS_LABEL[m.proposed_status] : "?"}</b>{!m.application_id && " (new card)"}</p>
                  <p className="truncate text-xs text-fg-muted">{m.subject} · {m.sender} · {since(m.received_at)}</p>
                </div>
                <div className="flex gap-2">
                  <form action={acceptInbox}><input type="hidden" name="id" value={m.id} /><button className="rounded-md bg-accent px-3 py-1.5 text-white">Accept</button></form>
                  <form action={dismissInbox}><input type="hidden" name="id" value={m.id} /><button className="rounded-md border border-border px-3 py-1.5 hover:bg-surface-2">Dismiss</button></form>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {mail && !mail.enabled && (
        <p className="mt-4 text-sm text-fg-muted">Tip: connect your mailbox in <Link href="/settings" className="text-accent">Settings → Email</Link> and interview invites, rejections and offers will show up here as suggested updates.</p>
      )}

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
                      <p className="mt-1 flex flex-wrap gap-x-2 text-xs">
                        <Link href={`/tracker/${a.id}`} className="text-accent">Details</Link>
                        {a.contacts.length > 0 && <span className="text-fg-muted">{a.contacts.length} contact{a.contacts.length > 1 ? "s" : ""}</span>}
                        {a.log.length > 0 && <span className="text-fg-muted">{a.log.length} logged</span>}
                        {a.follow_up_on && <span className="text-fg-muted">follow up {a.follow_up_on}</span>}
                      </p>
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
                <li key={a.id} className="truncate text-fg-muted"><Link href={`/tracker/${a.id}`} className="hover:text-accent">{a.job?.title} · {a.job?.company}</Link></li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </section>
  );
}
