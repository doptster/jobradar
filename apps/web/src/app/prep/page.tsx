import Link from "next/link";
import { prepDossier, prepMark, prepNewPlan, prepQuestions, prepRoutineDone, prepSetRoutine } from "@/lib/actions";
import { api, maybe, type BankItem, type Dossier, type LLMStatus, type PrepOverview, type PrepPlan, type QA, type Routine } from "@/lib/api";

type SP = Record<string, string | undefined>;
const CAT: Record<string, string> = { dsa: "Coding", system_design: "System design", behavioural: "Behavioural", leadership: "Leadership", mock: "Mock interview", company: "Company research" };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const fmt = (d: string) => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });

function Card({ title, hint, children, right }: { title: string; hint?: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div><h2 className="font-medium">{title}</h2>{hint && <p className="text-sm text-fg-muted">{hint}</p>}</div>
        {right}
      </div>
      <div className="mt-3">{children}</div>
    </section>
  );
}

export default async function PrepPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const [overview, routine, bank, llm] = await Promise.all([
    api<PrepOverview[]>("/prep/overview").catch(() => []), api<Routine>("/prep/routine").catch(() => null),
    api<BankItem[]>("/prep/bank").catch(() => []), maybe<LLMStatus>("/llm/status").catch(() => null),
  ]);
  const current = overview.find((o) => o.application_id === sp.app) ?? overview.find((o) => o.has_plan) ?? overview[0];
  const [plan, qs, dossier] = current ? await Promise.all([
    maybe<PrepPlan>(`/prep/plan/${current.application_id}`), maybe<QA[]>(`/prep/questions/${current.application_id}`), maybe<Dossier>(`/prep/dossier/${current.application_id}`),
  ]) : [null, null, null];
  const byDay = new Map<string, { s: PrepPlan["sessions"][number]; i: number }[]>();
  plan?.sessions.forEach((s, i) => byDay.set(s.day, [...(byDay.get(s.day) ?? []), { s, i }]));
  const today = new Date().toISOString().slice(0, 10);

  return (
    <section className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Interview prep</h1>
        <p className="mt-1 text-sm text-fg-muted">A plan starts automatically when an application moves to Interviewing. A light weekly routine keeps you sharp in between.</p>
      </div>

      {overview.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {overview.map((o) => (
            <Link key={o.application_id} href={`/prep?app=${o.application_id}`}
              className={`rounded-md border px-3 py-2 text-sm ${o.application_id === current?.application_id ? "border-accent bg-accent/10" : "border-border bg-surface hover:bg-surface-2"}`}>
              <b>{o.title}</b> · {o.company}
              <span className="block text-xs text-fg-muted">{o.has_plan ? `${o.done}/${o.total} done · interview ${o.interview_date ? fmt(o.interview_date) : "?"}` : "no plan yet"}</span>
            </Link>
          ))}
        </div>
      ) : (
        <p className="rounded-lg border border-border bg-surface p-4 text-sm text-fg-muted">No interviews yet. When you move an application to Screening or Interviewing on the <Link className="text-accent" href="/tracker">Tracker</Link>, its 2-week plan appears here.</p>
      )}

      {current && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <Card title={plan ? `Plan: ${plan.title}` : `No plan yet for ${current.title}`}
            hint={plan ? `${plan.band.replace("_", " ")} focus · interview ${fmt(plan.interview_date)}` : "Pick your interview date to build one."}
            right={
              <div className="flex flex-wrap items-center gap-2">
                <form action={prepNewPlan} className="flex items-center gap-2">
                  <input type="hidden" name="app" value={current.application_id} />
                  <input type="date" name="date" defaultValue={plan?.interview_date} className="rounded-md border border-border bg-bg px-2 py-1 text-sm" aria-label="Interview date" />
                  <button className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2">{plan ? "Rebuild" : "Build plan"}</button>
                </form>
                {plan && <a href={`/print/prep/${current.application_id}`} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2">Add to calendar (.ics)</a>}
                <Link href={`/prep/mock/${current.application_id}`} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2">Mock interview</Link>
              </div>
            }>
            {plan && (
              <ol className="space-y-3">
                {[...byDay.entries()].map(([day, items]) => (
                  <li key={day}>
                    <p className={`text-xs font-medium ${day === today ? "text-accent" : "text-fg-muted"}`}>{fmt(day)}{day === today && " · today"}</p>
                    <ul className="mt-1 space-y-1">
                      {items.map(({ s, i }) => (
                        <li key={i} className={`flex flex-wrap items-center gap-2 rounded-md border border-border px-3 py-2 text-sm ${s.done ? "opacity-60" : ""}`}>
                          <span className="w-28 shrink-0 text-xs text-fg-muted">{CAT[s.category] ?? s.category} · {s.minutes}m</span>
                          <span className="min-w-0 flex-1">{s.url ? <a href={s.url} target="_blank" rel="noreferrer" className="hover:text-accent">{s.title} ↗</a> : s.title}</span>
                          {s.done ? (
                            <form action={prepMark}><input type="hidden" name="app" value={current.application_id} /><input type="hidden" name="idx" value={i} /><input type="hidden" name="done" value="0" />
                              <button className="text-xs text-fg-muted underline">✓ done · undo</button></form>
                          ) : (
                            <span className="flex gap-1">
                              {[["1", "Hard"], ["2", "OK"], ["3", "Easy"]].map(([r, l]) => (
                                <form key={r} action={prepMark}><input type="hidden" name="app" value={current.application_id} /><input type="hidden" name="idx" value={i} /><input type="hidden" name="done" value="1" /><input type="hidden" name="rating" value={r} />
                                  <button className="rounded border border-border px-2 py-0.5 text-xs hover:bg-surface-2" title={`Mark done: felt ${l.toLowerCase()}`}>{l}</button></form>
                              ))}
                            </span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            )}
          </Card>

          <div className="space-y-4">
            <Card title="Likely questions" hint="Generated for this role and your resume. These are likely questions, not leaked ones."
              right={<form action={prepQuestions}><input type="hidden" name="app" value={current.application_id} /><button disabled={!llm?.configured} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2 disabled:opacity-50">{qs?.length ? "Regenerate" : "Generate"}</button></form>}>
              {!llm?.configured && <p className="text-sm text-fg-muted">Needs an LLM key on the server.</p>}
              <div className="space-y-2">
                {(qs ?? []).map((q, i) => (
                  <details key={i} className="rounded-md border border-border p-3 text-sm">
                    <summary className="cursor-pointer"><span className="text-xs text-fg-muted">{CAT[q.category] ?? q.category} · </span>{q.question}</summary>
                    <p className="mt-2 text-xs text-fg-muted">Why they ask: {q.why_asked}</p>
                    <p className="mt-2 whitespace-pre-line">{q.model_answer}</p>
                  </details>
                ))}
              </div>
            </Card>
            <Card title={`Company dossier: ${current.company}`} hint={dossier ? (dossier.grounded ? "From web search; every link came from the search results." : "From the job description only (no web search available).") : "What they do, recent news, stack and talking points."}
              right={<form action={prepDossier}><input type="hidden" name="app" value={current.application_id} /><button disabled={!llm?.configured} className="rounded-md border border-border px-3 py-1 text-sm hover:bg-surface-2 disabled:opacity-50">{dossier ? "Refresh" : "Build"}</button></form>}>
              {dossier && (
                <div className="space-y-2 text-sm">
                  <p>{dossier.summary}</p>
                  <ul className="list-disc pl-5">{dossier.talking_points.map((t) => <li key={t}>{t}</li>)}</ul>
                  {dossier.sources.length > 0 && <p className="text-xs text-fg-muted">Sources: {dossier.sources.map((s, i) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className="text-accent">{i ? ", " : ""}{s.title}</a>)}</p>}
                </div>
              )}
            </Card>
          </div>
        </div>
      )}

      {routine && (
        <Card title="This week's routine" hint="Short, regular practice. Items you rate easy come back less often; hard ones come back sooner.">
          {routine.focus?.length > 0 && (
            <p className="mb-2 rounded-md bg-accent/5 p-2 text-sm">Your mock-interview answers were weakest on <b>{routine.focus.map((c) => CAT[c] ?? c).join(", ")}</b>: put the extra time there this week.</p>
          )}
          <ul className="space-y-1">
            {routine.sessions.map((s) => (
              <li key={s.item_id ?? s.title} className="flex flex-wrap items-center gap-2 rounded-md border border-border px-3 py-2 text-sm">
                <span className="w-32 shrink-0 text-xs text-fg-muted">{fmt(s.day)} · {CAT[s.category]} · {s.minutes}m</span>
                <a href={s.url ?? "#"} target="_blank" rel="noreferrer" className="min-w-0 flex-1 hover:text-accent">{s.title} ↗</a>
                <span className="flex gap-1">
                  {[["1", "Hard"], ["2", "OK"], ["3", "Easy"]].map(([r, l]) => (
                    <form key={r} action={prepRoutineDone}><input type="hidden" name="item" value={s.item_id ?? ""} /><input type="hidden" name="rating" value={r} />
                      <button className="rounded border border-border px-2 py-0.5 text-xs hover:bg-surface-2">{l}</button></form>
                  ))}
                </span>
              </li>
            ))}
          </ul>
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-fg-muted">Change routine</summary>
            <form action={prepSetRoutine} className="mt-2 space-y-2">
              {[0, 1, 2, 3, 4].map((i) => {
                const s = routine.slots[i];
                return (
                  <div key={i} className="flex flex-wrap gap-2">
                    <select name={`day${i}`} defaultValue={s?.weekday ?? i} className="rounded-md border border-border bg-bg px-2 py-1">{DAYS.map((d, n) => <option key={d} value={n}>{d}</option>)}</select>
                    <select name={`cat${i}`} defaultValue={s?.category ?? ""} className="rounded-md border border-border bg-bg px-2 py-1"><option value="">(none)</option>{["dsa", "system_design", "behavioural", "leadership"].map((c) => <option key={c} value={c}>{CAT[c]}</option>)}</select>
                    <input name={`min${i}`} type="number" min={15} max={180} step={15} defaultValue={s?.minutes ?? 45} className="w-20 rounded-md border border-border bg-bg px-2 py-1" aria-label="Minutes" />
                  </div>
                );
              })}
              <button className="rounded-md bg-accent px-3 py-1.5 text-white">Save routine</button>
            </form>
          </details>
        </Card>
      )}

      <Card title="Question bank" hint={`${bank.length} curated items, each linking to its public source.`}>
        <div className="grid gap-3 md:grid-cols-2">
          {["system_design", "dsa", "behavioural", "leadership"].map((c) => (
            <details key={c} className="rounded-md border border-border p-3 text-sm">
              <summary className="cursor-pointer font-medium">{CAT[c]} ({bank.filter((b) => b.category === c).length})</summary>
              <ul className="mt-2 space-y-1">{bank.filter((b) => b.category === c).map((b) => <li key={b.id}><a href={b.url} target="_blank" rel="noreferrer" className="hover:text-accent">{b.title} ↗</a></li>)}</ul>
            </details>
          ))}
        </div>
      </Card>
    </section>
  );
}
