"use client";

import { AlertGuide } from "./AlertGuide";
import { CountryFloors } from "./CountryFloors";
import { EmailPasswordBox } from "./EmailPasswordBox";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";
import { getTitleFits, savePreferences, startFirstCrawl, suggestFromResume, syncEmail, testEmail, verifyBoard } from "@/lib/actions";
import type { KnownBoards, Prefs, Region, StarterList, Suggestions, TitleFit } from "@/lib/api";
import { UploadResume } from "./UploadResume";

const LEVELS = ["senior", "lead", "staff", "principal", "manager", "senior_manager", "head", "director", "vp"];
const LEVEL_LABEL: Record<string, string> = { senior_manager: "senior manager", vp: "VP" };
const COUNTRIES = [{ code: "MY", name: "Malaysia" }, { code: "SG", name: "Singapore" }];
const CURRENCIES = ["MYR", "SGD", "USD"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const WEIGHTS = [["level", "Level match"], ["skills", "Skills overlap"], ["experience", "Years of experience"], ["salary", "Salary vs floor"], ["location", "Location"], ["recency", "Freshness"]] as const;
// fit-score RuleScorer DEFAULT_WEIGHTS
const DEFAULT_WEIGHTS: Record<string, number> = { level: 0.25, skills: 0.3, experience: 0.1, salary: 0.15, location: 0.1, recency: 0.1 };

export const input = "rounded-md border border-border bg-bg px-3 py-2 text-base";
export const chipCls = (on: boolean) =>
  `rounded-full border px-3 py-1 text-sm transition ${on ? "border-accent bg-accent text-white" : "border-border text-fg-muted hover:text-fg"}`;

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-surface p-4">
      <h2 className="font-medium">{title}</h2>
      {hint && <p className="mb-3 text-sm text-fg-muted">{hint}</p>}
      <div className="space-y-3">{children}</div>
    </section>
  );
}

/** Editable list of short strings shown as removable chips, with an add box. */
export function Tags({ value, onChange, placeholder, suggestions = [] }: {
  value: string[]; onChange: (v: string[]) => void; placeholder: string; suggestions?: string[];
}) {
  const [draft, setDraft] = useState("");
  const add = (t: string) => { const x = t.trim(); if (x && !value.some((v) => v.toLowerCase() === x.toLowerCase())) onChange([...value, x]); setDraft(""); };
  const extra = suggestions.filter((s) => !value.some((v) => v.toLowerCase() === s.toLowerCase()));
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {value.map((v) => (
          <button type="button" key={v} onClick={() => onChange(value.filter((x) => x !== v))} className={chipCls(true)} title="Remove">{v} ×</button>
        ))}
        {extra.map((s) => (
          <button type="button" key={s} onClick={() => add(s)} className={chipCls(false)} title="Add">+ {s}</button>
        ))}
      </div>
      <input className={`${input} w-full sm:w-80`} value={draft} placeholder={placeholder}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); } }}
        onBlur={() => draft && add(draft)} />
    </div>
  );
}

function cronToUi(cron: string): { day: number; hour: number } {
  const [m, h, , , dow] = cron.split(" ");
  void m;
  return { day: Number.isFinite(+dow) ? +dow : 1, hour: Number.isFinite(+h) ? +h : 2 };
}

export function PrefsEditor({ initial, known, starter, mode, hasResume = false }: { initial: Prefs; known: KnownBoards; starter?: StarterList; mode: "wizard" | "settings"; hasResume?: boolean }) {
  const router = useRouter();
  const [p, setP] = useState<Prefs>(initial);
  const [sugg, setSugg] = useState<Suggestions | null>(null);
  const [step, setStep] = useState(0);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, start] = useTransition();
  const [custom, setCustom] = useState({ ats: "greenhouse", board: "", status: "" });
  const [mailMsg, setMailMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [resumeOk, setResumeOk] = useState(hasResume);
  const [fits, setFits] = useState<TitleFit[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  // titles chosen from the fit list drive the search titles and levels
  // `all` = the full fit list (passed explicitly so a fresh list isn't read from stale state)
  const chooseFits = (chosen: TitleFit[], all: TitleFit[] = fits ?? [], keepCustom = true) => set((d) => {
    const titles = chosen.flatMap((f) => [f.title, ...f.alt_titles.slice(0, 1)]);
    const custom = keepCustom ? d.search.titles.filter((t) => !all.some((f) => f.title === t || f.alt_titles.includes(t))) : [];
    d.search.titles = [...new Set([...titles, ...custom])];
    d.search.levels = [...new Set(chosen.map((f) => f.level))];
  });
  const loadFits = async (preselect: boolean) => {
    const fs = await getTitleFits();
    setFits(fs);
    if (preselect && fs.length) {
      // strong matches, else the best three that aren't a step down
      const up = fs.filter((f) => !f.note?.startsWith("a step below"));
      const strong = up.filter((f) => f.score >= 70);
      chooseFits(strong.length ? strong : up.slice(0, 3), fs, false);
    }
  };
  useEffect(() => { if (hasResume) void loadFits(mode === "wizard" && !initial.search.titles.length); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const isChosen = (f: TitleFit) => p.search.titles.includes(f.title);
  const toggleFit = (f: TitleFit) => {
    const chosen = (fits ?? []).filter((x) => (x === f ? !isChosen(x) : isChosen(x)));
    chooseFits(chosen);
  };

  const set = (fn: (d: Prefs) => void) => setP((prev) => { const d = structuredClone(prev); fn(d); return d; });
  const region = (code: string) => p.search.regions.find((r) => r.country === code);
  const toggleCountry = (code: string) => set((d) => {
    d.search.regions = region(code) ? d.search.regions.filter((r) => r.country !== code) : [...d.search.regions, { country: code, cities: [], remote: true } as Region];
  });
  const boards = (ats: string) => p.sources[ats]?.boards ?? [];
  const toggleBoard = (ats: string, b: string) => set((d) => {
    const cur = d.sources[ats] ?? { enabled: true, boards: [] };
    const list = cur.boards ?? [];
    cur.boards = list.includes(b) ? list.filter((x) => x !== b) : [...list, b];
    cur.enabled = cur.boards.length > 0;
    d.sources[ats] = cur;
  });

  const applySuggestions = (s: Suggestions) => set((d) => {
    d.profile.name = s.name ?? d.profile.name;
    d.profile.current_title = s.current_title ?? d.profile.current_title;
    d.profile.current_level = s.current_level;
    d.profile.years_experience = s.years_experience;
    d.profile.skills = s.skills;
    if (s.selected.length) d.search.titles = s.selected;
    if (s.levels.length) d.search.levels = s.levels;
    d.search.nice_to_have = s.skills.slice(0, 8);
  });

  const afterUpload = () => start(async () => {
    setResumeOk(true);
    const s = await suggestFromResume();
    if (s) { setSugg(s); applySuggestions(s); }
    await loadFits(true);
    setMsg({ ok: true, text: s ? `Read your resume: ${s.current_title ?? "title not found"}, ${s.years_experience ?? "?"} years, ${s.skills.length} skills.` : "Resume uploaded." });
  });

  const save = (thenCrawl: boolean) => start(async () => {
    const r = await savePreferences(p);
    if (r.error) { setMsg({ ok: false, text: r.error }); return; }
    if (thenCrawl) { await startFirstCrawl(); router.push("/?welcome=1"); return; }
    setMsg({ ok: true, text: "Saved. Fit scores are being recalculated." });
    router.refresh();
  });

  const { day, hour } = cronToUi(p.schedule.crawl_cron);
  const titleSugg = sugg?.titles ?? [];

  const sections = [
    {
      key: "resume", label: "Resume",
      node: (
        <Section title="Your resume" hint="JobRadar reads it to suggest titles, levels and skills, and to score fit. It stays on your server.">
          <UploadResume hasResume={resumeOk} onUploaded={afterUpload} />
          {resumeOk ? (
            <div className="rounded-md bg-surface-2 p-3 text-sm">
              <p className="font-medium">What JobRadar read</p>
              <p className="text-fg-muted">
                {p.profile.name ?? sugg?.name ?? "Name not found"} · {p.profile.current_title ?? "current title not found"} · {p.profile.years_experience ?? "?"} years
              </p>
              {p.profile.skills.length > 0 && <p className="mt-1 text-xs text-fg-muted">Skills: {p.profile.skills.join(", ")}</p>}
              <p className="mt-1 text-xs text-fg-muted">Something wrong? Fix your resume and upload it again, or adjust the fields in the next steps.</p>
            </div>
          ) : (
            <p className="text-sm text-fg-muted"><b>Required.</b> Your resume decides which titles fit you, every job&apos;s fit score, and what each job is missing. PDF only; it stays on your server.</p>
          )}
        </Section>
      ),
    },
    {
      key: "fits", label: "Titles that fit you",
      node: (
        <Section title="Titles that fit you" hint="Scored from your resume: years of experience, plus evidence of leadership, architecture, cross-team scope, hiring and strategy. Pick the ones to search for.">
          {!fits && <p className="text-sm text-fg-muted">{resumeOk ? "Reading your resume…" : "Upload your resume first."}</p>}
          {fits && fits.length === 0 && <p className="text-sm text-fg-muted">No titles could be scored. Check that your resume has role titles and dates.</p>}
          <ul className="space-y-2">
            {(fits ?? []).map((f) => (
              <li key={f.title} className={`rounded-md border p-3 ${isChosen(f) ? "border-accent bg-accent/5" : "border-border"}`}>
                <div className="flex flex-wrap items-center gap-3">
                  <input type="checkbox" aria-label={`Search for ${f.title}`} checked={isChosen(f)} onChange={() => toggleFit(f)} />
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{f.title} <span className="text-xs font-normal text-fg-muted">{f.track === "management" ? "management" : "individual contributor"}{f.note ? ` · ${f.note}` : ""}</span></p>
                    <div className="mt-1 flex items-center gap-2">
                      <span className="h-2 w-40 max-w-full overflow-hidden rounded-full bg-surface-2"><span className="block h-full rounded-full" style={{ width: `${f.score}%`, background: f.score >= 70 ? "var(--good)" : f.score >= 55 ? "var(--ok)" : "var(--fg-muted)" }} /></span>
                      <span className="text-sm tabular-nums">{Math.round(f.score)}% fit</span>
                      {f.open_jobs != null && <span className="text-xs text-fg-muted">· {f.open_jobs} open {f.open_jobs === 1 ? "job" : "jobs"} now</span>}
                    </div>
                  </div>
                  <button type="button" className="text-sm text-accent" onClick={() => setOpen(open === f.title ? null : f.title)}>{open === f.title ? "Hide why" : "Why?"}</button>
                </div>
                {open === f.title && (
                  <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
                    <div><p className="text-xs font-medium text-good">From your resume</p><ul className="list-disc pl-5 text-fg-muted">{f.reasons.map((r) => <li key={r}>{r}</li>)}</ul></div>
                    <div><p className="text-xs font-medium text-red-500">Gaps</p>{f.gaps.length ? <ul className="list-disc pl-5 text-fg-muted">{f.gaps.map((g) => <li key={g}>{g}</li>)}</ul> : <p className="text-fg-muted">None found.</p>}</div>
                  </div>
                )}
              </li>
            ))}
          </ul>
          <p className="text-xs text-fg-muted">Titles you tick become your search titles. You can add your own on the next step.</p>
        </Section>
      ),
    },
    {
      key: "targets", label: "Roles",
      node: (
        <Section title="Roles to look for" hint="Your seed titles. JobRadar also searches related titles at the levels you pick, including management roles like Head of Engineering.">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm">Current title<input className={`${input} mt-1 w-full`} value={p.profile.current_title ?? ""} onChange={(e) => set((d) => { d.profile.current_title = e.target.value; })} /></label>
            <label className="text-sm">Years of experience<input type="number" min={0} className={`${input} mt-1 w-full`} value={p.profile.years_experience ?? ""} onChange={(e) => set((d) => { d.profile.years_experience = e.target.value === "" ? null : +e.target.value; })} /></label>
          </div>
          <p className="text-sm font-medium">Titles</p>
          <Tags value={p.search.titles} onChange={(v) => set((d) => { d.search.titles = v; })} placeholder="Add a title and press Enter" suggestions={titleSugg} />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.search.expand_titles} onChange={(e) => set((d) => { d.search.expand_titles = e.target.checked; })} /> Also search related titles automatically</label>
          <p className="text-sm font-medium">Levels</p>
          <div className="flex flex-wrap gap-1.5">
            {LEVELS.map((l) => (
              <button type="button" key={l} className={chipCls(p.search.levels.includes(l))}
                onClick={() => set((d) => { d.search.levels = d.search.levels.includes(l) ? d.search.levels.filter((x) => x !== l) : [...d.search.levels, l]; })}>
                {LEVEL_LABEL[l] ?? l}
              </button>
            ))}
          </div>
        </Section>
      ),
    },
    {
      key: "where", label: "Where & pay",
      node: (
        <Section title="Where and pay" hint="Salaries are compared in your currency. Jobs still show their own currency first.">
          {COUNTRIES.map(({ code, name }) => {
            const r = region(code);
            return (
              <div key={code} className="flex flex-wrap items-center gap-3">
                <label className="flex w-32 items-center gap-2 text-sm"><input type="checkbox" checked={!!r} onChange={() => toggleCountry(code)} /> {name}</label>
                {r && (
                  <>
                    <input className={`${input} w-56`} placeholder="Cities (optional), comma separated" value={r.cities.join(", ")}
                      onChange={(e) => set((d) => { const x = d.search.regions.find((y) => y.country === code)!; x.cities = e.target.value.split(",").map((c) => c.trim()).filter(Boolean); })} />
                    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={r.remote} onChange={(e) => set((d) => { d.search.regions.find((y) => y.country === code)!.remote = e.target.checked; })} /> remote OK</label>
                  </>
                )}
              </div>
            );
          })}
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm">Currency<select className={`${input} mt-1 block`} value={p.search.salary.currency} onChange={(e) => set((d) => { d.search.salary.currency = e.target.value; })}>{CURRENCIES.map((c) => <option key={c}>{c}</option>)}</select></label>
            <label className="text-sm">Minimum per month<input type="number" step={1000} min={0} className={`${input} mt-1 block w-44`} value={p.search.salary.min_monthly ?? ""} onChange={(e) => set((d) => { d.search.salary.min_monthly = e.target.value === "" ? null : +e.target.value; })} /></label>
            <label className="text-sm">in<select className={`${input} mt-1 block`} value={p.search.salary.min_currency ?? p.search.salary.currency} onChange={(e) => set((d) => { d.search.salary.min_currency = e.target.value; })}>{CURRENCIES.map((c) => <option key={c}>{c}</option>)}</select></label>
          </div>
          <CountryFloors countries={p.search.regions.map((r) => r.country)} value={p.search.salary.by_country ?? {}} input={input}
            onChange={(v) => set((d) => { d.search.salary.by_country = v; })} />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.search.salary.include_estimated} onChange={(e) => set((d) => { d.search.salary.include_estimated = e.target.checked; })} /> Use estimated salaries when a job doesn&apos;t list one</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.search.salary.include_unknown} onChange={(e) => set((d) => { d.search.salary.include_unknown = e.target.checked; })} /> Keep jobs with no salary information</label>
        </Section>
      ),
    },
    {
      key: "skills", label: "Skills & filters",
      node: (
        <Section title="Skills and filters" hint="Nice-to-have skills raise the fit score. A job missing a must-have scores half as much. Excluded companies and keywords are dropped.">
          <p className="text-sm font-medium">Your skills</p>
          <Tags value={p.profile.skills} onChange={(v) => set((d) => { d.profile.skills = v; })} placeholder="Add a skill" />
          <p className="text-sm font-medium">Nice to have</p>
          <Tags value={p.search.nice_to_have} onChange={(v) => set((d) => { d.search.nice_to_have = v; })} placeholder="e.g. fintech" suggestions={(sugg?.skills ?? []).slice(0, 12)} />
          <p className="text-sm font-medium">Must have</p>
          <Tags value={p.search.must_have} onChange={(v) => set((d) => { d.search.must_have = v; })} placeholder="Leave empty unless it's a deal-breaker" />
          <p className="text-sm font-medium">Exclude companies</p>
          <Tags value={p.search.exclude_companies} onChange={(v) => set((d) => { d.search.exclude_companies = v; })} placeholder="e.g. your current employer" />
          <p className="text-sm font-medium">Exclude title keywords</p>
          <Tags value={p.search.exclude_keywords} onChange={(v) => set((d) => { d.search.exclude_keywords = v; })} placeholder="e.g. intern" />
        </Section>
      ),
    },
    {
      key: "watch", label: "Companies",
      node: (
        <Section title="Company watchlist" hint="JobRadar checks these companies' own job boards every crawl. MyCareersFuture covers the wider Singapore market.">
          {starter && (
            <div className="space-y-3" id="starter-list">
              <p className="text-sm text-fg-muted">
                Employers hiring tech roles in Malaysia and Singapore, each with a job board JobRadar can read (checked {starter.checked}; the number is their open MY/SG jobs then).
                Tick the ones you want.
                <span className="ml-2 inline-flex gap-2">
                  {(["my", "sg"] as const).map((c) => (
                    <button type="button" key={c} className="text-accent hover:underline" onClick={() => set((d) => {
                      for (const e of starter.employers.filter((x) => x.countries.includes(c))) {
                        const cur = d.sources[e.ats] ?? { enabled: true, boards: [] };
                        cur.boards = [...new Set([...(cur.boards ?? []), e.board])]; cur.enabled = true; d.sources[e.ats] = cur;
                      }
                    })}>Tick all hiring in {c === "my" ? "Malaysia" : "Singapore"}</button>
                  ))}
                </span>
              </p>
              {Object.entries(starter.groups).map(([g, label]) => {
                const list = starter.employers.filter((e) => e.group === g);
                if (!list.length) return null;
                return (
                  <div key={g}>
                    <p className="text-xs uppercase text-fg-muted">{label}</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {list.map((e) => (
                        <button type="button" key={e.ats + e.board} className={chipCls(boards(e.ats).includes(e.board))} onClick={() => toggleBoard(e.ats, e.board)}
                          title={`${e.ats} · ${e.board}`} data-employer={e.name} aria-pressed={boards(e.ats).includes(e.board)}>
                          {e.name} <span className="text-[11px] opacity-70">{e.countries.map((c) => c.toUpperCase()).join("·")}{e.open ? ` · ${e.open}` : ""}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
          {(() => {
            const inStarter = new Set((starter?.employers ?? []).map((e) => `${e.ats}:${e.board}`));
            const other = Object.keys(known).flatMap((ats) => [...new Set([...(starter ? [] : Object.keys(known[ats])), ...boards(ats)])]
              .filter((b) => !inStarter.has(`${ats}:${b}`)).map((b) => ({ ats, b, name: known[ats][b] ?? b })));
            return other.length > 0 && (
              <div>
                <p className="text-xs uppercase text-fg-muted">{starter ? "Other boards you added" : "Boards"}</p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {other.map(({ ats, b, name }) => (
                    <button type="button" key={ats + b} className={chipCls(boards(ats).includes(b))} onClick={() => toggleBoard(ats, b)} title={ats}>{name}</button>
                  ))}
                </div>
              </div>
            );
          })()}
          <label className="flex items-start gap-2 text-sm" id="remote-boards"><input type="checkbox" className="mt-1" checked={p.sources.remote_boards?.enabled ?? false} onChange={(e) => set((d) => { d.sources.remote_boards = { categories: ["software-dev", "devops"], country: (d.search.regions[0]?.country ?? "MY").toUpperCase(), ...(d.sources.remote_boards ?? {}), enabled: e.target.checked }; })} />
            <span>Also look at remote jobs open to Malaysia, Asia or anywhere <span className="block text-xs text-fg-muted">From Remotive&apos;s public job feed (software and DevOps), credited and linked back as its terms ask. Jobs limited to the US or Europe are left out. Free; no key needed.</span></span></label>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={p.sources.web_search?.enabled ?? false} onChange={(e) => set((d) => { d.sources.web_search = { max_queries: 6, ...(d.sources.web_search ?? {}), enabled: e.target.checked }; })} />
            <span>Also search the web with Claude for postings on company career pages <span className="block text-xs text-fg-muted">Needs an Anthropic API key on the server. Up to {Number(p.sources.web_search?.max_queries ?? 6)} searches per crawl, roughly US$0.02–0.05 each. Only links Claude actually found in search results are kept.</span></span></label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.sources.mycareersfuture?.enabled ?? false} onChange={(e) => set((d) => { d.sources.mycareersfuture = { ...(d.sources.mycareersfuture ?? {}), enabled: e.target.checked }; })} /> MyCareersFuture (Singapore job board)</label>
          <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
            <span className="text-sm">Add a company:</span>
            <select className={input} value={custom.ats} onChange={(e) => setCustom({ ...custom, ats: e.target.value, status: "" })}>{Object.keys(known).map((a) => <option key={a}>{a}</option>)}</select>
            <input className={`${input} w-44`} placeholder="board name" value={custom.board} onChange={(e) => setCustom({ ...custom, board: e.target.value.trim(), status: "" })} />
            <button type="button" className="rounded-md border border-border px-3 py-2 text-sm hover:bg-surface-2" disabled={!custom.board || pending}
              onClick={() => start(async () => {
                const r = await verifyBoard(custom.ats, custom.board);
                if (r.ok) { const b = r.board ?? custom.board; if (!boards(custom.ats).includes(b)) toggleBoard(custom.ats, b); setCustom({ ...custom, board: "", status: `Added (${r.jobs} open jobs in MY/SG).` }); }
                else setCustom({ ...custom, status: r.error ?? "Not found" });
              })}>Check &amp; add</button>
            {custom.status && <span className="text-sm text-fg-muted">{custom.status}</span>}
          </div>
          <p className="text-xs text-fg-muted">
            The board name comes from the company&apos;s careers URL: boards.greenhouse.io/<b>stripe</b>, jobs.smartrecruiters.com/<b>Grab</b>,
            for Workday <b>intel/wd1/External</b> (from intel.wd1.myworkdayjobs.com/External, or paste the whole URL), and for SuccessFactors career sites the site address, e.g. <b>careers.alliancebank.com.my</b>.
          </p>
        </Section>
      ),
    },
    ...(mode === "settings" ? [{
      key: "email", label: "Email",
      node: (
        <Section title="Email" hint="Reads your mailbox read-only every 30 minutes. Interview invites, rejections and offers become suggested tracker updates; job-alert emails (LinkedIn, JobStreet, Indeed, NodeFlair, Glints, Hiredly, MyCareersFuture) become jobs. Nothing is sent, moved or deleted.">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.email.enabled} onChange={(e) => set((d) => { d.email.enabled = e.target.checked; })} /> Connect my mailbox</label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm">IMAP server<input className={`${input} mt-1 w-full`} value={p.email.host} onChange={(e) => set((d) => { d.email.host = e.target.value.trim(); })} /></label>
            <label className="text-sm">Email address<input className={`${input} mt-1 w-full`} value={p.email.username} onChange={(e) => set((d) => { d.email.username = e.target.value.trim(); })} /></label>
          </div>
          <EmailPasswordBox />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={p.sources.email_alerts?.enabled ?? false} onChange={(e) => set((d) => { d.sources.email_alerts = { ...(d.sources.email_alerts ?? {}), enabled: e.target.checked, host: d.email.host, username: d.email.username }; })} /> Import jobs from job-alert emails at each crawl</label>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={p.email.job_mail_only ?? true} onChange={(e) => set((d) => { d.email.job_mail_only = e.target.checked; })} />
            <span>Only open emails that look job-related <span className="text-fg-muted">(recommended)</span>
              <span className="block text-xs text-fg-muted">JobRadar reads just the sender and subject first, and downloads an email only if it&apos;s from a job site or hiring system, mentions a job word (application, interview, offer, role…), or names a company you applied to. Everything else is never opened. Turn off only if a recruiter&apos;s email was missed.</span></span></label>
          <details className="rounded-md border border-border p-3 text-sm" id="gmail-steps">
            <summary className="cursor-pointer font-medium">Set up Gmail (about 5 minutes)</summary>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-fg-muted">
              <li>Turn on <b>2-Step Verification</b> in your Google Account (Security). App passwords only appear once it&apos;s on.</li>
              <li>Open <a className="text-accent" href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">myaccount.google.com/apppasswords</a>, name it “JobRadar” and create it. Google shows a 16-letter password once.</li>
              <li>Paste it into <b>App password</b> above and press <b>Save password</b> (spaces don&apos;t matter). Running your own server? You can put it in <code>.env</code> as <code>{p.email.password_env}</code> instead.</li>
              <li>Here: tick <b>Connect my mailbox</b>, enter your Gmail address, Save, then <b>Test connection</b>.</li>
            </ol>
            <p className="mt-2 text-xs text-fg-muted">The password is saved encrypted and never shown again. To revoke access at any time, delete the app password on the same Google page. Other providers (Outlook, Fastmail) work the same way with their IMAP server and an app password.</p>
          </details>
          <AlertGuide titles={p.search.titles} />
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="rounded-md border border-border px-3 py-2 text-sm hover:bg-surface-2" disabled={pending}
              onClick={() => start(async () => { const r = await testEmail(); setMailMsg({ ok: r.ok, text: r.ok ? `Connected: ${r.messages} messages in the folder.` : (r.error ?? "Failed") }); })}>Test connection</button>
            <button type="button" className="rounded-md border border-border px-3 py-2 text-sm hover:bg-surface-2" disabled={pending}
              onClick={() => start(async () => setMailMsg(await syncEmail()))}>Sync now</button>
            {mailMsg && <span className={`text-sm ${mailMsg.ok ? "text-good" : "text-red-500"}`}>{mailMsg.text}</span>}
          </div>
          <p className="text-xs text-fg-muted">Save first, so the test and sync use these settings.</p>
        </Section>
      ),
    }, {
      key: "advanced", label: "Advanced",
      node: (
        <Section title="Schedule and scoring" hint="When the weekly crawl runs, how strict “Apply now” is, and how fit is weighted.">
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm">Crawl day<select className={`${input} mt-1 block`} value={day} onChange={(e) => set((d) => { d.schedule.crawl_cron = `17 ${hour} * * ${e.target.value}`; })}>{DAYS.map((n, i) => <option key={n} value={i}>{n}</option>)}</select></label>
            <label className="text-sm">Hour<select className={`${input} mt-1 block`} value={hour} onChange={(e) => set((d) => { d.schedule.crawl_cron = `17 ${e.target.value} * * ${day}`; })}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:17</option>)}</select></label>
            <span className="pb-2 text-sm text-fg-muted">{p.schedule.timezone}</span>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm">Apply-now minimum fit<input type="number" min={50} max={100} className={`${input} mt-1 block w-28`} value={p.search.top_picks.min_fit} onChange={(e) => set((d) => { d.search.top_picks.min_fit = +e.target.value; })} /></label>
            <label className="text-sm">Posted within (days)<input type="number" min={1} max={90} className={`${input} mt-1 block w-28`} value={p.search.top_picks.max_age_days} onChange={(e) => set((d) => { d.search.top_picks.max_age_days = +e.target.value; })} /></label>
          </div>
          <div className="space-y-2">
            {WEIGHTS.map(([k, label]) => {
              const v = p.fit_weights?.[k] ?? DEFAULT_WEIGHTS[k];
              return (
                <label key={k} className="grid grid-cols-[9rem_1fr_3rem] items-center gap-3 text-sm">
                  {label}
                  <input type="range" min={0} max={0.6} step={0.05} value={v} onChange={(e) => set((d) => { d.fit_weights = { ...DEFAULT_WEIGHTS, ...(d.fit_weights ?? {}), [k]: +e.target.value }; })} />
                  <span className="text-right tabular-nums">{Math.round(v * 100)}</span>
                </label>
              );
            })}
            <p className="text-xs text-fg-muted">Weights are relative: they&apos;re normalised to add up to 100.</p>
          </div>
        </Section>
      ),
    }] : []),
  ];

  const status = msg && <p className={`text-sm ${msg.ok ? "text-good" : "text-red-500"}`}>{msg.text}</p>;

  if (mode === "settings") {
    return (
      <div className="space-y-4">
        {sections.map((s) => <div key={s.key}>{s.node}</div>)}
        <div className="sticky bottom-0 flex items-center gap-3 border-t border-border bg-bg py-3">
          <button className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60" disabled={pending} onClick={() => save(false)}>{pending ? "Saving…" : "Save preferences"}</button>
          {status}
        </div>
      </div>
    );
  }

  const last = sections.length;
  return (
    <div className="space-y-4">
      <ol className="flex flex-wrap gap-1 text-sm">
        {[...sections.map((s) => s.label), "Review"].map((l, i) => (
          <li key={l}><button type="button" disabled={i > 0 && !resumeOk} onClick={() => setStep(i)} className={`disabled:opacity-40 ${`rounded-full px-3 py-1 ${i === step ? "bg-accent text-white" : i < step ? "bg-surface-2" : "text-fg-muted"}`}`}>{i + 1}. {l}</button></li>
        ))}
      </ol>
      {status}
      {step < last ? sections[step].node : (
        <Section title="Review" hint="You can change all of this later in Settings.">
          <ul className="space-y-1 text-sm">
            <li><b>Titles:</b> {p.search.titles.join(", ") || "none"}{p.search.expand_titles && " (+ related titles)"}</li>
            <li><b>Levels:</b> {p.search.levels.join(", ") || "any"}</li>
            <li><b>Where:</b> {p.search.regions.map((r) => `${r.country}${r.cities.length ? ` (${r.cities.join(", ")})` : ""}${r.remote ? ", remote OK" : ""}`).join("; ")}</li>
            <li><b>Pay floor:</b> {p.search.salary.min_monthly ? `${p.search.salary.min_currency ?? p.search.salary.currency} ${p.search.salary.min_monthly.toLocaleString()}/month` : "none"}
              {Object.entries(p.search.salary.by_country ?? {}).filter(([, v]) => v.min_monthly != null).map(([c, v]) => ` · ${c}: ${v.currency ?? (c === "SG" ? "SGD" : "MYR")} ${v.min_monthly!.toLocaleString()}`).join("")}</li>
            <li><b>Skills:</b> {p.profile.skills.join(", ") || "none"}</li>
            <li><b>Companies:</b> {Object.values(p.sources).reduce((n, s) => n + (s.boards?.length ?? 0), 0)} boards{p.sources.mycareersfuture?.enabled && " + MyCareersFuture"}</li>
          </ul>
          <button className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-60" disabled={pending || !p.search.titles.length || !p.search.regions.length} onClick={() => save(true)}>
            {pending ? "Saving…" : "Save and find jobs"}
          </button>
          <p className="text-xs text-fg-muted">The first crawl takes about 3 minutes. Jobs appear as soon as it finishes.</p>
        </Section>
      )}
      <div className="flex justify-between">
        <button type="button" className="rounded-md border border-border px-3 py-1.5 text-sm disabled:opacity-40" disabled={step === 0} onClick={() => setStep(step - 1)}>← Back</button>
        {step < last && (
          <button type="button" className="rounded-md bg-accent px-4 py-1.5 text-sm font-medium text-white disabled:opacity-40" disabled={!resumeOk || pending}
            title={resumeOk ? undefined : "Upload your resume to continue"} onClick={() => setStep(step + 1)}>Next →</button>
        )}
      </div>
    </div>
  );
}
