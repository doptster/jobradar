import Link from "next/link";
import { notFound } from "next/navigation";
import { FitBadge } from "@/components/FitBadge";
import { OutreachPanel } from "@/components/OutreachPanel";
import { addLogEntry, deleteLogEntry, editLogEntry, moveApplication, saveContacts, saveNotes, setFollowUp } from "@/lib/actions";
import { api, maybe, since, STATUS_LABEL, type Application, type CallPrep, type LLMStatus, type LogEntry, type LogKind, type OutreachKind, type OutreachKindInfo, type Reminder } from "@/lib/api";

const KIND_LABEL: Record<LogKind, string> = { call: "Call", email: "Email", interview: "Interview", note: "Note" };
const field = "rounded-md border border-border bg-bg px-2 py-1.5 text-sm";
const btn = "rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-2";

function Card({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">{title}</h2>
      {sub && <p className="mb-3 text-xs text-fg-muted">{sub}</p>}
      {children}
    </section>
  );
}

type Event = { at: string; label: string; text: string; on: string | null; entry?: LogEntry; index?: number };

export default async function ApplicationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const a = await maybe<Application>(`/applications/${id}`);
  if (!a) notFound();
  const [call, reminders, outreachKinds, llm] = await Promise.all([
    a.job ? maybe<CallPrep>(`/prep/call/${a.job.fingerprint}`).catch(() => null) : null,
    api<Reminder[]>("/tracker/reminders").catch(() => [] as Reminder[]),
    api<OutreachKindInfo[]>("/outreach/kinds").catch(() => [] as OutreachKindInfo[]),
    maybe<LLMStatus>("/llm/status").catch(() => null),
  ]);
  const nextKind: OutreachKind = a.status === "interviewing" ? "thank_you" : ["applied", "screening"].includes(a.status) ? "follow_up" : "referral";
  const mine = reminders.filter((r) => r.application_id === a.id);

  // One timeline: status moves and your log entries, newest first.
  const events: Event[] = [
    ...a.history.map((h) => ({ at: h.at, label: "Status", text: `${h.from_status ? `${STATUS_LABEL[h.from_status]} → ` : ""}${STATUS_LABEL[h.to_status]}${h.note ? ` · ${h.note}` : ""}`, on: null })),
    ...a.log.map((e, index) => ({ at: e.at, label: KIND_LABEL[e.kind], text: e.text, on: e.on, entry: e, index })),
  ].sort((x, y) => y.at.localeCompare(x.at));

  return (
    <section className="space-y-4">
      <Link href="/tracker" className="text-sm text-accent">← Tracker</Link>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold">{a.job?.title ?? "Removed job"}</h1>
          <p className="text-sm text-fg-muted">
            {a.job?.company} · <b className="text-fg">{STATUS_LABEL[a.status]}</b>
            {a.job && <> · <Link href={`/jobs/${a.job.fingerprint}`} className="text-accent">Job page</Link></>}
          </p>
        </div>
        {a.job?.fit != null && <FitBadge score={a.job.fit} />}
      </header>

      {mine.length > 0 && (
        <ul className="space-y-1 rounded-lg border border-accent/40 bg-accent/5 p-3 text-sm">
          {mine.map((r) => <li key={r.kind + r.due}>{r.text}</li>)}
        </ul>
      )}

      {a.job && outreachKinds.length > 0 && (
        <OutreachPanel fp={a.job.fingerprint} kinds={outreachKinds} llm={!!llm?.configured} initialKind={nextKind}
          contact={a.contacts[0]?.name ?? ""} open={mine.length > 0} />
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Timeline" sub="Status changes and what you logged, newest first. Edit anything you logged; status changes are kept as they happened.">
          <form action={addLogEntry} className="mb-3 grid grid-cols-2 gap-2">
            <input type="hidden" name="id" value={a.id} />
            <select name="kind" aria-label="Kind" className={field} defaultValue="note">
              {(Object.keys(KIND_LABEL) as LogKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
            </select>
            <input type="date" name="on" aria-label="Date (optional)" title="When it happens or happened (optional)" className={field} />
            <input name="text" required placeholder="e.g. Call with Mei: budget SGD 20–24k, 3 rounds" className={`${field} col-span-2 min-w-0`} />
            <button className={`${btn} col-span-2`}>Add to timeline</button>
          </form>
          <ol className="space-y-2 text-sm">
            {events.map((e, i) => (
              <li key={i} className="border-l-2 border-border pl-3">
                <p className="text-xs text-fg-muted">{e.label} · {since(e.at)}{e.on && ` · on ${e.on}`}{e.entry?.edited_at && " · edited"}</p>
                <p className="whitespace-pre-wrap">{e.text}</p>
                {e.entry && (
                  <details className="mt-1" data-log-edit={e.index}>
                    <summary className="cursor-pointer text-xs text-accent">Edit</summary>
                    <form action={editLogEntry} className="mt-2 grid grid-cols-2 gap-2">
                      <input type="hidden" name="id" value={a.id} />
                      <input type="hidden" name="index" value={e.index} />
                      <input type="hidden" name="at" value={e.entry.at} />
                      <select name="kind" aria-label="Kind" className={field} defaultValue={e.entry.kind}>
                        {(Object.keys(KIND_LABEL) as LogKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
                      </select>
                      <input type="date" name="on" aria-label="Date (optional)" defaultValue={e.entry.on ?? ""} className={field} />
                      <textarea name="text" required aria-label="What happened" rows={3} defaultValue={e.entry.text} className={`${field} col-span-2 min-w-0`} />
                      <button className={btn}>Save</button>
                      <button formAction={deleteLogEntry} formNoValidate className={`${btn} text-red-500`}>Delete</button>
                    </form>
                  </details>
                )}
              </li>
            ))}
          </ol>
        </Card>

        <div className="space-y-4">
          <Card title="Follow up" sub={a.follow_up_on ? `You'll be reminded on ${a.follow_up_on}.` : "Pick a day and the Tracker will remind you."}>
            <form action={setFollowUp} className="flex flex-wrap gap-2">
              <input type="hidden" name="id" value={a.id} />
              <input type="date" name="on" aria-label="Follow up on" defaultValue={a.follow_up_on ?? ""} className={field} />
              <button className={btn}>Set</button>
              {a.follow_up_on && <button name="clear" value="1" className={btn}>Clear</button>}
            </form>
            {a.status === "offer" && (
              <Link href={`/offers?app=${a.id}`} className={`${btn} mt-3 inline-block`}>Record this offer and compare</Link>
            )}
            {a.allowed.length > 0 && (
              <form action={moveApplication} className="mt-3 flex flex-wrap gap-2">
                <input type="hidden" name="id" value={a.id} />
                <select name="to" defaultValue="" aria-label="Move to" className={field}>
                  <option value="" disabled>Move to…</option>
                  {a.allowed.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                </select>
                <button className={btn}>Move</button>
              </form>
            )}
          </Card>

          <Card title="Contacts" sub="Recruiters and people you're talking to.">
            {a.contacts.length > 0 && (
              <ul className="mb-3 divide-y divide-border text-sm">
                {a.contacts.map((c, i) => (
                  <li key={i} className="flex items-start justify-between gap-2 py-2">
                    <div className="min-w-0">
                      <p className="font-medium">{c.name}{c.role && <span className="font-normal text-fg-muted"> · {c.role}</span>}</p>
                      <p className="break-all text-xs text-fg-muted">
                        {[c.email && <a key="e" href={`mailto:${c.email}`} className="text-accent">{c.email}</a>, c.phone, c.link && <a key="l" href={c.link} target="_blank" rel="noreferrer" className="text-accent">profile</a>].filter(Boolean).map((x, j) => <span key={j}>{j > 0 && " · "}{x}</span>)}
                      </p>
                    </div>
                    <form action={saveContacts}>
                      <input type="hidden" name="id" value={a.id} />
                      <input type="hidden" name="current" value={JSON.stringify(a.contacts)} />
                      <button name="remove" value={i} className="text-xs text-fg-muted hover:text-red-500" aria-label={`Remove ${c.name}`}>Remove</button>
                    </form>
                  </li>
                ))}
              </ul>
            )}
            <form action={saveContacts} className="grid gap-2 sm:grid-cols-2">
              <input type="hidden" name="id" value={a.id} />
              <input type="hidden" name="current" value={JSON.stringify(a.contacts)} />
              <input name="name" required placeholder="Name" className={field} />
              <input name="role" placeholder="Role, e.g. Recruiter at Hays" className={field} />
              <input name="email" type="email" placeholder="Email" className={field} />
              <input name="phone" placeholder="Phone" className={field} />
              <input name="link" type="url" placeholder="LinkedIn link" className={`${field} sm:col-span-2`} />
              <button className={`${btn} sm:col-span-2`}>Add contact</button>
            </form>
          </Card>

          <Card title="Notes">
            <form action={saveNotes} className="space-y-2">
              <input type="hidden" name="id" value={a.id} />
              <textarea name="notes" defaultValue={a.notes} rows={4} aria-label="Notes" className={`${field} w-full`} />
              <button className={btn}>Save notes</button>
            </form>
            {call?.notes && (
              <div className="mt-3 border-t border-border pt-3 text-sm">
                <p className="text-xs text-fg-muted">Recruiter-call notes{call.notes_updated && ` · ${since(call.notes_updated)}`} (edit on the <Link href={`/jobs/${a.job?.fingerprint}`} className="text-accent">job page</Link>)</p>
                <p className="whitespace-pre-wrap">{call.notes}</p>
              </div>
            )}
          </Card>
        </div>
      </div>
    </section>
  );
}
