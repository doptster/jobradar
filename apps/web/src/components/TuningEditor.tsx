"use client";

import Link from "next/link";
import { useEffect, useRef, useState, useTransition } from "react";
import { previewTuning, saveTuning } from "@/lib/actions";
import type { Choice, DealChoice, Prefs, TuningOut, TuningPreview, VisaChoice } from "@/lib/api";
import { CountryFloors } from "./CountryFloors";
import { Tags, input } from "./PrefsEditor";

const CHOICES: { v: Choice; label: string; hint: string }[] = [
  { v: "want", label: "Want", hint: "Score as usual" },
  { v: "ok", label: "OK", hint: "Keep, but score lower" },
  { v: "hide", label: "Hide", hint: "Leave out of your list and Apply now" },
];
const VISA: { v: VisaChoice; label: string; hint: string }[] = [
  { v: "ignore", label: "Ignore", hint: "Treat like any other job" },
  { v: "ok", label: "Score lower", hint: "Keep, minus the OK points" },
  { v: "hide", label: "Hide", hint: "Leave out of your list and Apply now" },
];
const card = "rounded-lg border border-border bg-surface p-4";
// same approximate rates as the server (jobradar_core.fx); display only
const DEAL: { v: DealChoice; label: string }[] = [{ v: "ignore", label: "Fine with it" }, { v: "lower", label: "Score lower" }, { v: "hide", label: "Hide" }];
const FX: Record<string, number> = { USD: 1, SGD: 1.3, MYR: 4.25 };
const convert = (v: number, from: string, to: string) => (v / (FX[from] ?? 1)) * (FX[to] ?? 1);

export function TuningEditor({ initial, search }: { initial: TuningOut; search: Prefs["search"] }) {
  const [t, setT] = useState(initial.tuning);
  const [choice, setChoice] = useState<Record<string, Choice>>(Object.fromEntries(initial.specialties.map((s) => [s.key, s.choice])));
  const [hideKw, setHideKw] = useState(initial.exclude_keywords);
  const [visaFor, setVisaFor] = useState(new Set(initial.needs_visa_for));
  const [visa, setVisa] = useState<Record<string, VisaChoice>>(Object.fromEntries(initial.work_auth.map((w) => [w.flag, w.choice])));
  const [deal, setDeal] = useState<Record<string, DealChoice>>(Object.fromEntries((initial.dealbreakers ?? []).map((d) => [d.key, d.choice])));
  const [expand, setExpand] = useState(search.expand_titles);
  const [skip, setSkip] = useState(new Set(search.skip_titles.map((x) => x.toLowerCase())));
  const [days, setDays] = useState(search.posted_within_days);
  const [picks, setPicks] = useState(search.top_picks);
  const [pay, setPay] = useState(search.salary);
  const [pv, setPv] = useState<TuningPreview | null>(null);
  const [pvErr, setPvErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [saving, start] = useTransition();
  const seq = useRef(0);

  const tuning = { ...t, specialties: choice, needs_visa_for: [...visaFor], work_auth: visa, dealbreakers: deal };
  const key = JSON.stringify([tuning, hideKw]);
  useEffect(() => {
    const n = ++seq.current;
    const id = setTimeout(async () => {
      const r = await previewTuning(tuning, hideKw);
      if (n !== seq.current) return; // a newer change is on its way
      if ("error" in r) setPvErr(r.error); else { setPv(r); setPvErr(null); }
    }, 400);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const save = () => start(async () => {
    const r = await saveTuning({
      tuning,
      search: { salary: pay, exclude_keywords: hideKw, expand_titles: expand, skip_titles: initial.titles.filter((x) => skip.has(x.title.toLowerCase())).map((x) => x.title), posted_within_days: days, top_picks: picks },
    });
    setMsg(r.error ? { ok: false, text: r.error } : { ok: true, text: "Saved. Rescoring your jobs now; the Jobs page updates in a few seconds." });
  });

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="min-w-0 space-y-4">
        <section className={card}>
          <h2 className="font-medium">Specialties</h2>
          <p className="mt-1 text-sm text-fg-muted">What kind of engineering each job is, read from its title and description. Yours are pre-set from your resume.</p>
          <ul className="mt-3 divide-y divide-border">
            {initial.specialties.map((s) => (
              <li key={s.key} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                <div className="min-w-0 flex-1 basis-48">
                  <span className="font-medium">{s.label}</span>
                  <span className="ml-2 text-xs text-fg-muted">{s.jobs} {s.jobs === 1 ? "job" : "jobs"}</span>
                  {s.yours && <span className="ml-2 rounded-full bg-good/15 px-2 py-0.5 text-xs text-good" title={s.evidence ?? ""}>from your resume</span>}
                  {s.yours && s.evidence && <p className="truncate text-xs text-fg-muted">“{s.evidence}”</p>}
                </div>
                <div role="radiogroup" aria-label={s.label} className="flex overflow-hidden rounded-md border border-border text-sm">
                  {CHOICES.map((c) => (
                    <button key={c.v} type="button" role="radio" aria-checked={choice[s.key] === c.v} title={c.hint}
                      onClick={() => setChoice({ ...choice, [s.key]: c.v })}
                      className={`px-3 py-1 ${choice[s.key] === c.v ? (c.v === "hide" ? "bg-red-500 text-white" : c.v === "ok" ? "bg-ok text-white" : "bg-accent text-white") : "hover:bg-surface-2"}`}>{c.label}</button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-fg-muted">{initial.unclear_jobs} jobs don&apos;t say clearly; they&apos;re scored as usual.</p>
          <label className="mt-3 flex flex-wrap items-center gap-3 text-sm">
            <span>&ldquo;OK&rdquo; and &ldquo;Score lower&rdquo; jobs lose</span>
            <input type="range" min={0} max={40} step={5} value={t.ok_penalty} onChange={(e) => setT({ ...t, ok_penalty: +e.target.value })} aria-label="OK penalty" />
            <span className="tabular-nums">−{t.ok_penalty} points</span>
          </label>
        </section>

        <section className={card}>
          <h2 className="font-medium">Your minimum pay</h2>
          <p className="mt-1 text-sm text-fg-muted">Used for the salary part of every fit score and for Apply now. Salaries are compared in {pay.currency}.</p>
          <div className="mt-3 flex flex-wrap items-end gap-3 text-sm">
            <label>Per month
              <span className="mt-1 flex">
                <input type="number" min={0} step={500} className={`${input} w-36 rounded-r-none`} value={pay.min_monthly ?? ""}
                  onChange={(e) => setPay({ ...pay, min_monthly: e.target.value === "" ? null : +e.target.value })} aria-label="Minimum monthly pay" />
                <select className={`${input} rounded-l-none border-l-0`} value={pay.min_currency ?? pay.currency} aria-label="Currency of your minimum"
                  onChange={(e) => setPay({ ...pay, min_currency: e.target.value })}>
                  {["MYR", "SGD", "USD"].map((c) => <option key={c}>{c}</option>)}
                </select>
              </span>
            </label>
            {pay.min_monthly != null && (pay.min_currency ?? pay.currency) !== pay.currency && (
              <span className="pb-2 text-fg-muted">≈ {pay.currency} {Math.round(convert(pay.min_monthly, pay.min_currency ?? pay.currency, pay.currency)).toLocaleString()}</span>
            )}
          </div>
          <div className="mt-3"><CountryFloors countries={search.regions.map((r) => r.country)} value={pay.by_country ?? {}} input={input} onChange={(v) => setPay({ ...pay, by_country: v })} /></div>
          <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={pay.include_estimated} onChange={(e) => setPay({ ...pay, include_estimated: e.target.checked })} /> Use estimated pay when a job doesn&apos;t list it</label>
          <label className="mt-1 flex items-center gap-2 text-sm"><input type="checkbox" checked={picks.require_salary} onChange={(e) => setPicks({ ...picks, require_salary: e.target.checked })} /> Apply now: only jobs whose pay is known to clear my minimum</label>
        </section>

        <section className={card}>
          <h2 className="font-medium">Work visa</h2>
          <p className="mt-1 text-sm text-fg-muted">Some job ads limit who can apply. JobRadar reads that from the description and quotes it on the job page.</p>
          <div className="mt-3 flex flex-wrap gap-4 text-sm">
            {initial.work_auth_countries.map((c) => (
              <label key={c} className="flex items-center gap-2">
                <input type="checkbox" checked={visaFor.has(c)} onChange={(e) => { const s = new Set(visaFor); if (e.target.checked) s.add(c); else s.delete(c); setVisaFor(s); }} />
                I&apos;d need a work visa for {c === "SG" ? "Singapore" : c} jobs
              </label>
            ))}
          </div>
          <ul className={`mt-2 divide-y divide-border ${visaFor.size ? "" : "opacity-50"}`}>
            {initial.work_auth.map((w) => (
              <li key={w.flag} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                <div className="min-w-0 flex-1 basis-48">
                  <span className="font-medium">{w.label}</span>
                  <span className="ml-2 text-xs text-fg-muted">{w.jobs} {w.jobs === 1 ? "job" : "jobs"}</span>
                  {w.example && <p className="truncate text-xs text-fg-muted" title={w.example}>e.g. “{w.example}”</p>}
                </div>
                <div role="radiogroup" aria-label={w.label} className="flex overflow-hidden rounded-md border border-border text-sm">
                  {VISA.map((c) => (
                    <button key={c.v} type="button" role="radio" aria-checked={visa[w.flag] === c.v} title={c.hint} disabled={!visaFor.size}
                      onClick={() => setVisa({ ...visa, [w.flag]: c.v })}
                      className={`px-3 py-1 ${visa[w.flag] === c.v ? (c.v === "hide" ? "bg-red-500 text-white" : c.v === "ok" ? "bg-ok text-white" : "bg-accent text-white") : "hover:bg-surface-2"}`}>{c.label}</button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
          {!visaFor.size && <p className="mt-1 text-xs text-fg-muted">Tick a country above to act on these. The job pages still show the label.</p>}
        </section>

        <section className={card} id="dealbreakers">
          <h2 className="font-medium">Dealbreakers</h2>
          <p className="mt-1 text-sm text-fg-muted">Read from each job&apos;s title and description; the job page quotes the line. <b>Fine with it</b> is the default: the condition doesn&apos;t change the score. Or choose to score those jobs lower, or hide them.</p>
          <ul className="mt-2 divide-y divide-border">
            {(initial.dealbreakers ?? []).map((d) => (
              <li key={d.key} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2" data-dealbreaker={d.key}>
                <div className="min-w-0 flex-1 basis-48">
                  <span className="font-medium">{d.label}</span>
                  <span className="ml-2 text-xs text-fg-muted">{d.jobs} {d.jobs === 1 ? "job" : "jobs"}</span>
                  {d.example && <p className="truncate text-xs text-fg-muted" title={d.example}>e.g. “{d.example}”</p>}
                </div>
                <div role="radiogroup" aria-label={d.label} className="flex overflow-hidden rounded-md border border-border text-sm">
                  {DEAL.map((c) => (
                    <button key={c.v} type="button" role="radio" aria-checked={(deal[d.key] ?? "ignore") === c.v}
                      onClick={() => setDeal({ ...deal, [d.key]: c.v })}
                      className={`px-3 py-1 ${(deal[d.key] ?? "ignore") === c.v ? (c.v === "hide" ? "bg-red-500 text-white" : c.v === "lower" ? "bg-ok text-white" : "bg-accent text-white") : "hover:bg-surface-2"}`}>{c.label}</button>
                  ))}
                </div>
              </li>
            ))}
          </ul>
          <label className="mt-2 flex items-center gap-3 text-sm">“Score lower” takes off
            <input type="range" min={0} max={30} step={5} value={t.dealbreaker_penalty ?? 10} onChange={(e) => setT({ ...t, dealbreaker_penalty: +e.target.value })} aria-label="Dealbreaker penalty" />
            <span className="tabular-nums">{t.dealbreaker_penalty ?? 10} points</span>
          </label>
          <label className="mt-2 flex items-center gap-2 text-sm"><input type="checkbox" checked={t.learn ?? true} onChange={(e) => setT({ ...t, learn: e.target.checked })} /> Learn from my choices (after 30 saved / Not-for-me jobs, nudge fit by up to ±10)</label>
        </section>

        <section className={card}>
          <h2 className="font-medium">Keywords</h2>
          <h3 className="mt-3 text-sm font-medium">Hide jobs whose title contains</h3>
          <div className="mt-1"><Tags value={hideKw} onChange={setHideKw} placeholder="e.g. test, QA, sales — Enter to add" suggestions={["test", "QA", "intern", "sales"]} /></div>
          <h3 className="mt-4 text-sm font-medium">Boost jobs that mention</h3>
          <div className="mt-1"><Tags value={t.boost_keywords} onChange={(v) => setT({ ...t, boost_keywords: v })} placeholder="e.g. payments, Kafka — Enter to add" /></div>
          <label className="mt-2 flex flex-wrap items-center gap-3 text-sm">
            <span>Boost by</span>
            <input type="range" min={0} max={20} step={1} value={t.boost_points} onChange={(e) => setT({ ...t, boost_points: +e.target.value })} aria-label="Boost points" />
            <span className="tabular-nums">+{t.boost_points} points</span>
          </label>
        </section>

        <section className={card}>
          <h2 className="font-medium">Finder</h2>
          <p className="mt-1 text-sm text-fg-muted">What the weekly crawl searches for. These apply from the next crawl.</p>
          <label className="mt-3 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={expand} onChange={(e) => setExpand(e.target.checked)} /> Also search related titles (Staff, Principal, Head of…)
          </label>
          {expand && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {initial.titles.map((x) => {
                const off = skip.has(x.title.toLowerCase());
                return (
                  <button key={x.title} type="button" aria-pressed={!off}
                    onClick={() => { const s = new Set(skip); if (off) s.delete(x.title.toLowerCase()); else s.add(x.title.toLowerCase()); setSkip(s); }}
                    className={`rounded-full border px-3 py-1 text-sm ${off ? "border-border text-fg-muted line-through" : "border-accent bg-accent/10"}`}>{x.title}</button>
                );
              })}
            </div>
          )}
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <label className="text-sm">Jobs posted within (days)
              <input type="number" min={1} max={90} className={`${input} mt-1 w-full`} value={days} onChange={(e) => setDays(+e.target.value || 14)} /></label>
            <label className="text-sm">Apply now: minimum fit
              <input type="number" min={0} max={100} className={`${input} mt-1 w-full`} value={picks.min_fit} onChange={(e) => setPicks({ ...picks, min_fit: +e.target.value })} /></label>
            <label className="text-sm">Apply now: posted within (days)
              <input type="number" min={1} max={90} className={`${input} mt-1 w-full`} value={picks.max_age_days} onChange={(e) => setPicks({ ...picks, max_age_days: +e.target.value })} /></label>
            <label className="text-sm">Apply now: how many (max 3)
              <input type="number" min={1} max={3} className={`${input} mt-1 w-full`} value={picks.limit} onChange={(e) => setPicks({ ...picks, limit: Math.min(3, Math.max(1, +e.target.value || 3)) })} /></label>
          </div>
          <p className="mt-3 text-xs text-fg-muted">Fit-score weights are in <Link className="text-accent" href="/settings">Settings → Advanced</Link>.</p>
        </section>

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={save} disabled={saving} className="rounded-md bg-accent px-4 py-2 font-medium text-white disabled:opacity-60">{saving ? "Saving…" : "Save and rescore"}</button>
          {msg && <span className={`text-sm ${msg.ok ? "text-good" : "text-red-500"}`}>{msg.text} {msg.ok && <Link className="text-accent" href="/">Back to jobs →</Link>}</span>}
        </div>
      </div>

      <aside className={`${card} h-fit lg:sticky lg:top-4`} aria-live="polite">
        <h2 className="font-medium">Preview</h2>
        <p className="text-xs text-fg-muted">Your top 20 with these settings, before you save.</p>
        {pvErr && <p className="mt-2 text-sm text-red-500">{pvErr}</p>}
        {!pv && !pvErr && <p className="mt-2 text-sm text-fg-muted">Scoring…</p>}
        {pv && (
          <>
            <p className="mt-2 text-sm"><b>{pv.hidden}</b> hidden · <b>{pv.lowered}</b> scored lower · <b>{pv.boosted}</b> boosted <span className="text-fg-muted">of {pv.total}</span></p>
            {pv.newly_hidden.length > 0 && <p className="mt-1 text-xs text-fg-muted">Newly hidden: {pv.newly_hidden.join(" · ")}</p>}
            <ol className="mt-2 divide-y divide-border text-sm">
              {pv.top.map((r) => {
                const move = r.before_rank == null ? null : r.before_rank - r.rank;
                return (
                  <li key={r.fingerprint} className="flex gap-2 py-1.5">
                    <span className="w-5 shrink-0 text-right tabular-nums text-fg-muted">{r.rank}</span>
                    <div className="min-w-0 flex-1">
                      <Link href={`/jobs/${r.fingerprint}`} className="block truncate hover:underline">{r.title}</Link>
                      <span className="block truncate text-xs text-fg-muted">{r.company}{r.why ? ` · ${r.why}` : ""}</span>
                    </div>
                    <div className="shrink-0 text-right tabular-nums">
                      <span>{r.before != null && Math.round(r.before) !== Math.round(r.after) ? <><span className="text-fg-muted">{Math.round(r.before)}→</span>{Math.round(r.after)}</> : Math.round(r.after)}</span>
                      <span className={`block text-xs ${move == null ? "text-accent" : move > 0 ? "text-good" : move < 0 ? "text-red-500" : "text-fg-muted"}`}>{move == null ? "new" : move > 0 ? `↑${move}` : move < 0 ? `↓${-move}` : ""}</span>
                    </div>
                  </li>
                );
              })}
            </ol>
          </>
        )}
      </aside>
    </div>
  );
}
